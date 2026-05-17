"""VRBO active listings within each market bbox.

Same dual purpose and same anti-bot posture as the Airbnb scraper:
attempt the public search, never bypass a wall, mark partial on block.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from src.scrapers.base import Scraper
from src.log import get_logger

log = get_logger("ingest")

_PRICE_RE = re.compile(r"\$([\d,]+)")
_BEDS_RE = re.compile(r"(\d+)\s*(?:bed|br)", re.I)
_BATHS_RE = re.compile(r"([\d.]+)\s*(?:bath|ba)", re.I)
_SLEEP_RE = re.compile(r"sleeps?\s*(\d+)", re.I)
_REVIEW_RE = re.compile(r"(\d+)\s*review", re.I)


def _bbox_url(m: dict) -> str:
    b = m["bbox"]
    return (
        "https://www.vrbo.com/search?"
        f"&boundingBox={b['max_lat']},{b['min_lon']},"
        f"{b['min_lat']},{b['max_lon']}"
    )


def _occupancy(reviews: int) -> float:
    if not reviews:
        return 0.0
    return min(0.85, round((reviews / 0.5 * 3) / 365.0, 3))


class VrboScraper(Scraper):
    source = "vrbo"
    needs_browser = True

    def fetch_market(self, slug: str, market: dict) -> list[dict]:
        url = _bbox_url(market)
        html = self.render(url)  # raises Blocked on a wall
        self.save_raw(slug, html, ext="html")
        soup = BeautifulSoup(html, "lxml")
        rows: list[dict] = []
        for card in soup.select('[data-stid="lodging-card-responsive"], '
                                'article, [data-testid="property-card"]'):
            text = card.get_text(" ", strip=True)
            link = card.select_one('a[href]')
            if not link or "/" not in link.get("href", ""):
                continue
            href = link["href"]
            price_m = _PRICE_RE.search(text)
            beds_m = _BEDS_RE.search(text)
            baths_m = _BATHS_RE.search(text)
            sleep_m = _SLEEP_RE.search(text)
            rev_m = _REVIEW_RE.search(text)
            reviews = int(rev_m.group(1)) if rev_m else 0
            rows.append({
                "source": "vrbo",
                "market": slug,
                "listing_id": href.split("?")[0],
                "title": text[:120] or None,
                "latitude": None,
                "longitude": None,
                "nightly_rate": float(price_m.group(1).replace(",", ""))
                if price_m else None,
                "beds": int(beds_m.group(1)) if beds_m else None,
                "baths": float(baths_m.group(1)) if baths_m else None,
                "sleeps": int(sleep_m.group(1)) if sleep_m else None,
                "review_count": reviews,
                "occupancy": _occupancy(reviews),
                "url": href if href.startswith("http")
                else "https://www.vrbo.com" + href,
                "scraped_at": None,
            })
        if not rows:
            log.warning(f"[vrbo] {market['name']}: 0 cards parsed "
                        "(layout drift or soft block) -- partial")
        return rows
