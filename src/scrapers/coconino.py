"""Coconino County parcel/assessor data (Forest Lakes, Munds Park,
Kachina Village).

Strategy: query the county's public ArcGIS parcel layer (stable JSON, no
anti-bot). The layer URL is resolved in this order:
  1. env var COCONINO_PARCEL_LAYER
  2. cached discovery from a previous run
  3. live discovery against the county ArcGIS REST roots
`uv run python -m src.cli verify` re-runs discovery and prints what it found so
the owner can confirm it on the open network of his Mac.
"""
from __future__ import annotations

import os

from src.config import RAW_DIR
from src.scrapers.arcgis import discover_parcel_layer, pick, query_features
from src.scrapers.base import Scraper
from src.log import get_logger

log = get_logger("ingest")

# Public ArcGIS REST roots to probe during discovery. These are the
# county's GIS hosts; the exact service path is discovered, not assumed.
REST_ROOTS = [
    "https://gis.coconino.az.gov/arcgis/rest/services",
    "https://services.arcgis.com/coconino/arcgis/rest/services",
]
_CACHE = RAW_DIR / "coconino" / "resolved_layer.txt"


def resolve_layer() -> str | None:
    if os.environ.get("COCONINO_PARCEL_LAYER"):
        return os.environ["COCONINO_PARCEL_LAYER"]
    if _CACHE.exists():
        return _CACHE.read_text().strip() or None
    found = discover_parcel_layer(REST_ROOTS)
    if found:
        _CACHE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE.write_text(found)
    return found


def normalize(a: dict, slug: str) -> dict:
    situs = pick(a, "SITUS_ADDRESS", "SITUS", "PHYSICAL_ADDRESS",
                 "PROP_ADDR", "SitusAddress")
    mail = pick(a, "MAIL_ADDRESS", "OWNER_ADDRESS", "MAILING_ADDRESS",
                "MAIL_ADDR1", "OwnerAddr")
    return {
        "county": "Coconino",
        "parcel_number": str(pick(a, "PARCEL", "APN", "PARCELID",
                                  "PARCEL_NUM", "ParcelNumber") or ""),
        "market": slug,
        "situs_address": situs,
        "situs_city": pick(a, "SITUS_CITY", "PROP_CITY", "SitusCity"),
        "situs_zip": str(pick(a, "SITUS_ZIP", "PROP_ZIP", "ZIP",
                              "SitusZip") or ""),
        "owner_name": pick(a, "OWNER", "OWNER_NAME", "OwnerName"),
        "owner_mailing_address": mail,
        "owner_mailing_city": pick(a, "MAIL_CITY", "OWNER_CITY", "MailCity"),
        "owner_mailing_state": pick(a, "MAIL_STATE", "OWNER_STATE",
                                    "MailState"),
        "owner_mailing_zip": str(pick(a, "MAIL_ZIP", "OWNER_ZIP",
                                      "MailZip") or ""),
        "property_type_raw": pick(a, "USE_CODE", "LANDUSE", "PROP_TYPE",
                                  "USE_DESC", "PropertyClass"),
        "property_type": None,  # mapped in pipeline/ingest.py
        "year_built": pick(a, "YEAR_BUILT", "YRBLT", "YearBuilt", cast=int),
        "improvement_sqft": pick(a, "LIVING_AREA", "SQFT", "BLDG_SQFT",
                                 "TOTAL_SQFT", "LivingArea", cast=int),
        "lot_acres": pick(a, "ACRES", "ACREAGE", "LOT_ACRES",
                          "GIS_ACRES", cast=float),
        "bedrooms": pick(a, "BEDROOMS", "BEDS", "NUM_BED",
                         "Bedrooms", cast=int),
        "bathrooms": pick(a, "BATHROOMS", "BATHS", "NUM_BATH",
                          "Bathrooms", cast=float),
        "last_sale_date": pick(a, "SALE_DATE", "LAST_SALE_DATE",
                               "DEED_DATE", "SaleDate"),
        "last_sale_price": pick(a, "SALE_PRICE", "LAST_SALE_PRICE",
                                "SalePrice", cast=float),
        "assessed_value": pick(a, "FCV", "FULL_CASH_VALUE", "ASSESSED",
                               "TOTAL_VALUE", "AssessedValue", cast=float),
        "ownership_start_date": pick(a, "SALE_DATE", "DEED_DATE",
                                     "TRANSFER_DATE", "OwnershipDate"),
        "latitude": a.get("_lat"),
        "longitude": a.get("_lon"),
        "recent_refi": 0,
        "scraped_at": None,  # stamped on ingest
    }


class CoconinoScraper(Scraper):
    source = "coconino"

    def fetch_market(self, slug: str, market: dict) -> list[dict]:
        if market["county"] != "Coconino":
            return []
        layer = resolve_layer()
        if not layer:
            raise RuntimeError(
                "Coconino parcel ArcGIS layer not found. Run "
                "`uv run python -m src.cli verify` on the Mac, or set "
                "COCONINO_PARCEL_LAYER in .env.")
        zips = market.get("zips", [])
        zip_clause = " OR ".join(
            f"SITUS_ZIP LIKE '{z}%' OR PROP_ZIP LIKE '{z}%' "
            f"OR ZIP LIKE '{z}%'" for z in zips
        ) or "1=1"
        rows, raw = [], []
        for attrs in query_features(layer, zip_clause):
            raw.append(attrs)
            rows.append(normalize(attrs, slug))
        import json
        self.save_raw(slug, json.dumps(raw, default=str), ext="json")
        return [r for r in rows if r["parcel_number"]]
