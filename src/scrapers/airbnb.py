"""Airbnb active listings within each market bbox.

Dual purpose: (1) ADR/occupancy comps for scoring, (2) flag parcels that
are ALREADY operating as STRs (excluded from the buy box).

Airbnb is aggressively bot-protected. Per the brief we do NOT bypass
anti-bot: we attempt the public map-search page with a headed browser,
and if a wall appears we log it, mark the run partial, and continue so
the owner can decide whether to buy a data feed for this layer.
"""
from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from src.scrapers.base import Scraper
from src.log import get_logger

log = get_logger("ingest")

_PRICE_RE = re.compile(r"\$([\d,]+)")
_BEDS_RE = re.compile(r"(\d+)\s*bed", re.I)
_BATHS_RE = re.compile(r"([\d.]+)\s*bath", re.I)
_GUEST_RE = re.compile(r"(\d+)\s*guest", re.I)
_REVIEW_RE = re.compile(r"(\d+)\s*review", re.I)


def _bbox_url(m: dict) -> str:
    b = m["bbox"]
    return (
        "https://www.airbnb.com/s/homes?refinement_paths%5B%5D=%2Fhomes"
        f"&ne_lat={b['max_lat']}&ne_lng={b['max_lon']}"
        f"&sw_lat={b['min_lat']}&sw_lng={b['min_lon']}"
        "&search_by_map=true&zoom=13"
    )


def _occupancy(reviews: int) -> float:
    """Rough occupancy proxy: reviews map to booked nights. ~50% of stays
    leave a review, avg stay ~3 nights, listing age unknown so this is a
    conservative annualized fraction capped at 0.85."""
    if not reviews:
        return 0.0
    booked_nights = reviews / 0.5 * 3
    return min(0.85, round(booked_nights / 365.0, 3))


class AirbnbScraper(Scraper):
    source = "airbnb"
    needs_browser = True

    def fetch_market(self, slug: str, market: dict) -> list[dict]:
        url = _bbox_url(market)
        html = self.render(url)  # raises Blocked on a wall
        self.save_raw(slug, html, ext="html")
        soup = BeautifulSoup(html, "lxml")
        rows: list[dict] = []
        for card in soup.select('[itemprop="itemListElement"], [data-testid="card-container"]'):
            text = card.get_text(" ", strip=True)
            link = card.select_one('a[href*="/rooms/"]')
            if not link:
                continue
            href = link.get("href", "")
            lid_m = re.search(r"/rooms/(\d+)", href)
            price_m = _PRICE_RE.search(text)
            beds_m = _BEDS_RE.search(text)
            baths_m = _BATHS_RE.search(text)
            guest_m = _GUEST_RE.search(text)
            rev_m = _REVIEW_RE.search(text)
            reviews = int(rev_m.group(1)) if rev_m else 0
            rows.append({
                "source": "airbnb",
                "market": slug,
                "listing_id": lid_m.group(1) if lid_m else href,
                "title": (link.get("aria-label") or text[:120]) or None,
                "latitude": None,
                "longitude": None,
                "nightly_rate": float(price_m.group(1).replace(",", ""))
                if price_m else None,
                "beds": int(beds_m.group(1)) if beds_m else None,
                "baths": float(baths_m.group(1)) if baths_m else None,
                "sleeps": int(guest_m.group(1)) if guest_m else None,
                "review_count": reviews,
                "occupancy": _occupancy(reviews),
                "url": "https://www.airbnb.com" + href.split("?")[0],
                "scraped_at": None,
            })
        if not rows:
            log.warning(f"[airbnb] {market['name']}: 0 cards parsed "
                        "(layout drift or soft block) -- partial")
        return rows
