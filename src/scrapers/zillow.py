"""Zillow active for-sale listings -- exclusion signal only.

We only need addresses currently listed for sale so the filter can drop
them. We use the public search-results page (no Zestimate, no logged-in
features). Zillow is bot-protected; on a wall we log and mark partial.
"""
from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from src.scrapers.base import Scraper
from src.log import get_logger

log = get_logger("ingest")


def _search_url(zip_code: str) -> str:
    return f"https://www.zillow.com/homes/for_sale/{zip_code}_rb/"


class ZillowScraper(Scraper):
    source = "zillow"
    needs_browser = True

    def fetch_market(self, slug: str, market: dict) -> list[dict]:
        rows: list[dict] = []
        for zip_code in market.get("zips", []):
            html = self.render(_search_url(zip_code))  # Blocked on wall
            self.save_raw(f"{slug}_{zip_code}", html, ext="html")
            soup = BeautifulSoup(html, "lxml")
            # Zillow embeds results as JSON-LD and in card markup; try both.
            for tag in soup.select('script[type="application/ld+json"]'):
                try:
                    data = json.loads(tag.string or "{}")
                except (json.JSONDecodeError, TypeError):
                    continue
                items = data if isinstance(data, list) else [data]
                for it in items:
                    addr = (it.get("address") or {}) if isinstance(it, dict) else {}
                    line = addr.get("streetAddress")
                    if line:
                        rows.append(self._row(slug, line, addr.get("postalCode"),
                                              it.get("url")))
            for card in soup.select("address"):
                line = card.get_text(" ", strip=True)
                if line:
                    rows.append(self._row(slug, line, zip_code, None))
            self.throttle()
        return rows

    def _row(self, slug, address, zip_code, url) -> dict:
        return {
            "source": "zillow",
            "market": slug,
            "address": address,
            "zip": str(zip_code or ""),
            "price": None,
            "beds": None,
            "baths": None,
            "url": url or f"zillow:{slug}:{address}",
            "latitude": None,
            "longitude": None,
            "scraped_at": None,
        }
