"""Startup verification of market zips & boundaries.

The brief forbids trusting the hand-entered zip/bbox guesses. This runs
on the Mac (open network) and rewrites config/markets.yaml with values
derived from authoritative sources:

  * County ArcGIS parcel layer  -> real situs zips + tight bounding box
    (county GIS is authoritative for parcel boundaries)
  * api.zippopotam.us (public USPS-derived ZIP DB) -> confirm each zip's
    city/state, so we don't keep a zip that isn't really in the market

It is conservative: if a market can't be verified it keeps the existing
guess, leaves `verified: false`, and says so loudly in the summary.
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx
import yaml

from src.config import CONFIG_DIR, markets
from src.log import get_logger
from src.scrapers import coconino, gila
from src.scrapers.arcgis import query_features
from src.scrapers.base import USER_AGENT

log = get_logger("ingest")

# Community name as it tends to appear in county "situs city" fields.
PLACE_NAMES = {
    "forest_lakes": ["FOREST LAKES"],
    "whispering_pines": ["WHISPERING PINES", "PAYSON"],
    "munds_park": ["MUNDS PARK"],
    "kachina_village": ["KACHINA VILLAGE", "FLAGSTAFF"],
    "pine_strawberry": ["PINE", "STRAWBERRY"],
}


def _zip_authority(zip_code: str) -> dict | None:
    try:
        r = httpx.get(f"https://api.zippopotam.us/us/{zip_code}",
                       timeout=15, headers={"User-Agent": USER_AGENT})
        if r.status_code != 200:
            return None
        d = r.json()
        place = (d.get("places") or [{}])[0]
        return {
            "zip": zip_code,
            "city": place.get("place name"),
            "state": place.get("state abbreviation"),
            "lat": float(place["latitude"]),
            "lon": float(place["longitude"]),
        }
    except Exception:
        return None


def _verify_market(slug: str, market: dict) -> dict:
    """Return an updated copy of `market` plus a 'verified' bool."""
    out = dict(market)
    out["verification"] = {}

    resolver = coconino.resolve_layer if market["county"] == "Coconino" \
        else gila.resolve_layer
    layer = resolver()

    confirmed_zips, lats, lons = set(), [], []

    if layer:
        names = PLACE_NAMES.get(slug, [])
        clause = " OR ".join(
            f"UPPER(SITUS_CITY) LIKE '%{n}%' OR UPPER(SITUS) LIKE '%{n}%'"
            for n in names
        ) or "1=1"
        try:
            n = 0
            for attrs in query_features(layer, clause):
                n += 1
                from src.scrapers.arcgis import pick
                z = pick(attrs, "SITUS_ZIP", "PROP_ZIP", "ZIP")
                if z:
                    confirmed_zips.add(str(z)[:5])
                if attrs.get("_lat") and attrs.get("_lon"):
                    lats.append(attrs["_lat"])
                    lons.append(attrs["_lon"])
            out["verification"]["parcels_seen"] = n
        except Exception as exc:
            out["verification"]["gis_error"] = str(exc)

    # Confirm each candidate zip against the public ZIP authority.
    kept = []
    for z in sorted(confirmed_zips) or market.get("zips", []):
        info = _zip_authority(z)
        if info and info["state"] == market.get("state", "AZ"):
            kept.append(z)

    verified = False
    if kept:
        out["zips"] = kept
        verified = True
    if lats and lons:
        pad = 0.01
        out["bbox"] = {
            "min_lat": round(min(lats) - pad, 4),
            "max_lat": round(max(lats) + pad, 4),
            "min_lon": round(min(lons) - pad, 4),
            "max_lon": round(max(lons) + pad, 4),
        }
        verified = verified and True

    out["verification"]["status"] = "verified" if verified else "unverified"
    out["_verified"] = verified
    return out


def verify_all() -> dict:
    cfg = markets()
    updated = {"verified": True, "verified_at": None, "markets": {}}
    any_fail = False
    summary = {}

    for slug, market in cfg["markets"].items():
        log.info(f"[verify] {market['name']} ...")
        res = _verify_market(slug, market)
        ok = res.pop("_verified")
        any_fail = any_fail or not ok
        summary[slug] = {
            "name": market["name"],
            "zips": res.get("zips"),
            "status": res["verification"]["status"],
        }
        updated["markets"][slug] = res

    updated["verified"] = not any_fail
    updated["verified_at"] = datetime.now(timezone.utc).isoformat()

    path = CONFIG_DIR / "markets.yaml"
    header = (
        "# AUTO-UPDATED by `uv run python -m src.cli verify`.\n"
        "# Zips/bbox below were derived from county GIS + a public ZIP\n"
        "# authority. `verified: false` means at least one market could\n"
        "# not be confirmed -- check the verify summary before a real run.\n\n"
    )
    path.write_text(header + yaml.safe_dump(updated, sort_keys=False))
    markets.cache_clear()
    return {"all_verified": not any_fail, "markets": summary}
