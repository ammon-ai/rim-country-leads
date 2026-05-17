"""Realtor.com active for-sale listings -- exclusion signal only.

Same minimal purpose as the Zillow scraper: collect currently-listed
addresses so the filter can drop them. Public search page only.
"""
from __future__ import annotations

import json

from bs4 import BeautifulSoup

from src.scrapers.base import Scraper
from src.log import get_logger

log = get_logger("ingest")


def _search_url(zip_code: str) -> str:
    return f"https://www.realtor.com/realestateandhomes-search/{zip_code}"


class RealtorScraper(Scraper):
    source = "realtor"
    needs_browser = True

    def fetch_market(self, slug: str, market: dict) -> list[dict]:
        rows: list[dict] = []
        for zip_code in market.get("zips", []):
            html = self.render(_search_url(zip_code))  # Blocked on wall
            self.save_raw(f"{slug}_{zip_code}", html, ext="html")
            soup = BeautifulSoup(html, "lxml")
            nxt = soup.select_one("#__NEXT_DATA__")
            if nxt and nxt.string:
                try:
                    blob = json.dumps(json.loads(nxt.string))
                except (json.JSONDecodeError, TypeError):
                    blob = ""
                for m in _iter_addresses(blob):
                    rows.append(self._row(slug, m, zip_code))
            for card in soup.select('[data-testid="card-address"], '
                                    '.address, [data-label="pc-address"]'):
                line = card.get_text(" ", strip=True)
                if line:
                    rows.append(self._row(slug, line, zip_code))
            self.throttle()
        return rows

    def _row(self, slug, address, zip_code) -> dict:
        return {
            "source": "realtor",
            "market": slug,
            "address": address,
            "zip": str(zip_code or ""),
            "price": None,
            "beds": None,
            "baths": None,
            "url": f"realtor:{slug}:{address}",
            "latitude": None,
            "longitude": None,
            "scraped_at": None,
        }


def _iter_addresses(blob: str):
    """Pull "line":"123 Main St" style address fragments from the embedded
    Next.js JSON without assuming its exact (drift-prone) shape."""
    import re
    seen = set()
    for m in re.finditer(r'"line"\s*:\s*"([^"]{6,80})"', blob):
        v = m.group(1)
        if v not in seen and any(c.isdigit() for c in v):
            seen.add(v)
            yield v
