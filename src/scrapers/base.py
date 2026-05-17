"""Shared scraper plumbing.

Every scraper subclasses Scraper and implements `fetch_market(slug, market)
-> list[dict]`. The base handles: randomized rate limiting, raw-response
persistence for replay, block/CAPTCHA detection, and never crashing the
pipeline (failures are logged, the run is marked partial, execution
continues).
"""
from __future__ import annotations

import math
import random
import time
from datetime import date
from pathlib import Path

import httpx

from src.config import RAW_DIR
from src.log import get_logger

log = get_logger("ingest")

# One request per 2s minimum, jittered up to 4s. Per the brief.
_MIN_DELAY = 2.0
_MAX_DELAY = 4.0

_BLOCK_MARKERS = (
    "captcha", "are you a human", "access denied", "request blocked",
    "px-captcha", "perimeterx", "cf-chl", "unusual traffic", "bot detection",
)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


class Blocked(Exception):
    """Raised when a source serves a CAPTCHA / anti-bot wall."""


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def looks_blocked(text: str, status: int) -> bool:
    if status in (403, 429, 503):
        return True
    low = text[:4000].lower()
    return any(m in low for m in _BLOCK_MARKERS)


class Scraper:
    source = "base"          # subclass overrides
    needs_browser = False    # set True to use Playwright instead of httpx

    def __init__(self) -> None:
        self.blocked_markets: list[str] = []
        self.errors: list[str] = []

    # ---- rate limiting ------------------------------------------------
    @staticmethod
    def throttle() -> None:
        time.sleep(random.uniform(_MIN_DELAY, _MAX_DELAY))

    # ---- raw persistence ---------------------------------------------
    def _raw_dir(self) -> Path:
        d = RAW_DIR / self.source / date.today().isoformat()
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save_raw(self, slug: str, content: str, ext: str = "html") -> None:
        try:
            (self._raw_dir() / f"{slug}.{ext}").write_text(content)
        except Exception as exc:  # never let debug persistence kill a run
            log.warning(f"[{self.source}] could not save raw for {slug}: {exc}")

    # ---- http helpers -------------------------------------------------
    def get(self, url: str, *, params: dict | None = None,
            headers: dict | None = None, client: httpx.Client | None = None) -> str:
        h = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
        h.update(headers or {})
        owns = client is None
        client = client or httpx.Client(timeout=25, follow_redirects=True)
        try:
            resp = client.get(url, params=params, headers=h)
            if looks_blocked(resp.text, resp.status_code):
                raise Blocked(f"{url} -> {resp.status_code}")
            resp.raise_for_status()
            return resp.text
        finally:
            if owns:
                client.close()

    def render(self, url: str) -> str:
        """Headed Playwright fallback. Used only when needs_browser is True
        or requests+BS4 fail. Detects block walls and raises Blocked."""
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            page = browser.new_page(user_agent=USER_AGENT)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(2500)
                html = page.content()
            finally:
                browser.close()
        if looks_blocked(html, 200):
            raise Blocked(f"{url} -> browser wall")
        return html

    # ---- driver -------------------------------------------------------
    def fetch_market(self, slug: str, market: dict) -> list[dict]:
        raise NotImplementedError

    def run(self, market_items: list[tuple[str, dict]]) -> tuple[list[dict], bool]:
        """Returns (rows, partial). Never raises."""
        rows: list[dict] = []
        partial = False
        for slug, market in market_items:
            try:
                got = self.fetch_market(slug, market)
                rows.extend(got)
                log.info(f"[{self.source}] {market['name']}: {len(got)} rows")
            except Blocked as exc:
                partial = True
                self.blocked_markets.append(slug)
                log.warning(f"[{self.source}] BLOCKED on {market['name']}: {exc} "
                            f"-- run marked partial, continuing")
            except Exception as exc:
                partial = True
                self.errors.append(f"{slug}: {exc}")
                log.error(f"[{self.source}] {market['name']} failed: {exc} "
                          f"-- continuing")
            finally:
                self.throttle()
        return rows, partial
