"""Gila County parcel/assessor data (Whispering Pines, Pine/Strawberry).

Same ArcGIS strategy as Coconino. Gila's GIS is less polished; expect
field-name drift and run `uv run python -m src.cli verify` to re-confirm the
layer. Override with env var GILA_PARCEL_LAYER if discovery misses.
"""
from __future__ import annotations

import json
import os

from src.config import RAW_DIR
from src.scrapers.arcgis import discover_parcel_layer, pick, query_features
from src.scrapers.base import Scraper
from src.log import get_logger

log = get_logger("ingest")

REST_ROOTS = [
    "https://gis.gilacountyaz.gov/arcgis/rest/services",
    "https://services.arcgis.com/gila/arcgis/rest/services",
    "https://maps.gilacountyaz.gov/arcgis/rest/services",
]
_CACHE = RAW_DIR / "gila" / "resolved_layer.txt"


def resolve_layer() -> str | None:
    if os.environ.get("GILA_PARCEL_LAYER"):
        return os.environ["GILA_PARCEL_LAYER"]
    if _CACHE.exists():
        return _CACHE.read_text().strip() or None
    found = discover_parcel_layer(REST_ROOTS)
    if found:
        _CACHE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE.write_text(found)
    return found


def normalize(a: dict, slug: str) -> dict:
    return {
        "county": "Gila",
        "parcel_number": str(pick(a, "PARCEL", "APN", "PARCELID",
                                  "PARCEL_NUM", "ParcelNumber") or ""),
        "market": slug,
        "situs_address": pick(a, "SITUS_ADDRESS", "SITUS", "PHYSICAL_ADDR",
                              "PROP_ADDR", "SitusAddress"),
        "situs_city": pick(a, "SITUS_CITY", "PROP_CITY", "SitusCity"),
        "situs_zip": str(pick(a, "SITUS_ZIP", "PROP_ZIP", "ZIP",
                              "SitusZip") or ""),
        "owner_name": pick(a, "OWNER", "OWNER_NAME", "OwnerName"),
        "owner_mailing_address": pick(a, "MAIL_ADDRESS", "OWNER_ADDRESS",
                                      "MAILING_ADDRESS", "MAIL_ADDR1"),
        "owner_mailing_city": pick(a, "MAIL_CITY", "OWNER_CITY", "MailCity"),
        "owner_mailing_state": pick(a, "MAIL_STATE", "OWNER_STATE",
                                    "MailState"),
        "owner_mailing_zip": str(pick(a, "MAIL_ZIP", "OWNER_ZIP",
                                      "MailZip") or ""),
        "property_type_raw": pick(a, "USE_CODE", "LANDUSE", "PROP_TYPE",
                                  "USE_DESC", "PropertyClass"),
        "property_type": None,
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
        "scraped_at": None,
    }


class GilaScraper(Scraper):
    source = "gila"

    def fetch_market(self, slug: str, market: dict) -> list[dict]:
        if market["county"] != "Gila":
            return []
        layer = resolve_layer()
        if not layer:
            raise RuntimeError(
                "Gila parcel ArcGIS layer not found. Run "
                "`uv run python -m src.cli verify` on the Mac, or set "
                "GILA_PARCEL_LAYER in .env.")
        zips = market.get("zips", [])
        zip_clause = " OR ".join(
            f"SITUS_ZIP LIKE '{z}%' OR PROP_ZIP LIKE '{z}%' "
            f"OR ZIP LIKE '{z}%'" for z in zips
        ) or "1=1"
        rows, raw = [], []
        for attrs in query_features(layer, zip_clause):
            raw.append(attrs)
            rows.append(normalize(attrs, slug))
        self.save_raw(slug, json.dumps(raw, default=str), ext="json")
        return [r for r in rows if r["parcel_number"]]
