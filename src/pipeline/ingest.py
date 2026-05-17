"""Stage 1: run scrapers and load normalized rows into SQLite.

Idempotent: parcels upsert on (county, parcel_number); listings upsert on
their natural keys. Re-running a day does not duplicate.
"""
from __future__ import annotations

from datetime import datetime, timezone

from src.config import filters, market_items
from src.log import get_logger
from src.pipeline.db import connect, upsert_parcel
from src.scrapers.airbnb import AirbnbScraper
from src.scrapers.coconino import CoconinoScraper
from src.scrapers.gila import GilaScraper
from src.scrapers.realtor import RealtorScraper
from src.scrapers.vrbo import VrboScraper
from src.scrapers.zillow import ZillowScraper

log = get_logger("ingest")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _map_property_type(raw: str | None) -> str | None:
    if not raw:
        return None
    low = str(raw).lower()
    kw = filters()["property_type_keywords"]
    for ptype, needles in kw.items():
        if any(n in low for n in needles):
            return ptype
    return None


def _ingest_parcels(rows: list[dict]) -> int:
    stamp = _now()
    with connect() as conn:
        for r in rows:
            r["scraped_at"] = stamp
            r["property_type"] = _map_property_type(r.get("property_type_raw"))
            upsert_parcel(conn, r)
    return len(rows)


def _ingest_listings_active(rows: list[dict]) -> int:
    stamp = _now()
    with connect() as conn:
        for r in rows:
            conn.execute(
                "INSERT INTO listings_active "
                "(source,market,address,zip,price,beds,baths,url,"
                " latitude,longitude,scraped_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(source,url) DO UPDATE SET "
                "address=excluded.address, scraped_at=excluded.scraped_at",
                (r["source"], r["market"], r["address"], r["zip"], r["price"],
                 r["beds"], r["baths"], r["url"], r["latitude"],
                 r["longitude"], stamp),
            )
    return len(rows)


def _ingest_listings_str(rows: list[dict]) -> int:
    stamp = _now()
    with connect() as conn:
        for r in rows:
            conn.execute(
                "INSERT INTO listings_str "
                "(source,market,listing_id,title,latitude,longitude,"
                " nightly_rate,beds,baths,sleeps,review_count,occupancy,"
                " url,scraped_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(source,listing_id) DO UPDATE SET "
                "nightly_rate=excluded.nightly_rate, "
                "review_count=excluded.review_count, "
                "occupancy=excluded.occupancy, scraped_at=excluded.scraped_at",
                (r["source"], r["market"], r["listing_id"], r["title"],
                 r["latitude"], r["longitude"], r["nightly_rate"], r["beds"],
                 r["baths"], r["sleeps"], r["review_count"], r["occupancy"],
                 r["url"], stamp),
            )
    return len(rows)


def run_ingest() -> dict:
    """Run every scraper, persist, return a per-source summary."""
    mi = market_items()
    result = {"sources": {}, "partial": False, "blocked": []}

    for scraper, sink, label in (
        (CoconinoScraper(), _ingest_parcels, "coconino"),
        (GilaScraper(), _ingest_parcels, "gila"),
        (AirbnbScraper(), _ingest_listings_str, "airbnb"),
        (VrboScraper(), _ingest_listings_str, "vrbo"),
        (ZillowScraper(), _ingest_listings_active, "zillow"),
        (RealtorScraper(), _ingest_listings_active, "realtor"),
    ):
        rows, partial = scraper.run(mi)
        n = sink(rows) if rows else 0
        result["sources"][label] = {
            "rows": n,
            "partial": partial,
            "blocked_markets": scraper.blocked_markets,
        }
        if partial:
            result["partial"] = True
        if scraper.blocked_markets:
            result["blocked"].append(label)
        log.info(f"[ingest] {label}: {n} rows"
                 + (" (partial)" if partial else ""))

    return result
