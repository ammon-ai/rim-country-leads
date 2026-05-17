"""Stage 2: apply the buy-box. Writes the `candidates` table.

Pure decision logic lives in `evaluate()` so it is unit-tested without a
database. `run_filter()` wires it to SQLite.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime

from src.config import filters, markets
from src.log import get_logger
from src.pipeline.db import connect
from src.scrapers.base import haversine_miles

log = get_logger("ingest")


def _norm_addr(a: str | None) -> str:
    if not a:
        return ""
    a = a.lower()
    a = re.sub(r"[#.,]", " ", a)
    a = re.sub(r"\b(unit|apt|ste|suite|lot)\b.*$", "", a)
    a = re.sub(r"\b(street|st|avenue|ave|road|rd|drive|dr|lane|ln|court|ct|"
               r"circle|cir|place|pl|trail|trl|way|loop|hwy|highway)\b", "", a)
    return re.sub(r"\s+", " ", a).strip()


def _years_owned(start: str | None) -> float | None:
    if start in (None, "", " "):
        return None
    s = str(start).strip()
    for cand in (s, s.split("T")[0], s.split(" ")[0]):
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d", "%m-%d-%Y",
                    "%Y-%m-%dT%H:%M:%S"):
            try:
                d = datetime.strptime(cand, fmt).date()
                return round((date.today() - d).days / 365.25, 1)
            except ValueError:
                continue
    # ArcGIS often stores dates as epoch milliseconds.
    try:
        d = datetime.utcfromtimestamp(float(s) / 1000.0).date()
        return round((date.today() - d).days / 365.25, 1)
    except (ValueError, OverflowError, OSError):
        return None


def _entity_problem(owner: str | None, f: dict) -> str | None:
    if not owner:
        return None
    low = owner.lower()
    for kw in f["excluded_owner_keywords"]:
        if kw in low:
            return f"excluded_entity:{kw.strip()}"
    is_trust = any(k in low for k in f["trust_keywords"])
    if is_trust:
        if any(k in low for k in f["messy_trust_keywords"]):
            return "messy_trust"
        if not f.get("allow_single_grantor_trust", True):
            return "trust_not_allowed"
    return None


def evaluate(parcel: dict, market: dict, f: dict,
             listed_addrs: set[str],
             str_points: list[tuple[float, float]]) -> list[str]:
    """Return a list of failed-rule strings. Empty list == passes buy box."""
    fails: list[str] = []

    pt = parcel.get("property_type")
    if pt not in f["allowed_property_types"]:
        fails.append(f"property_type:{parcel.get('property_type_raw')}")

    min_sqft = (f["min_sqft_cabin"] if market.get("cabin_market")
                else f["min_sqft_default"])
    sqft = parcel.get("improvement_sqft") or 0
    if sqft < min_sqft:
        fails.append(f"sqft:{sqft}<{min_sqft}")

    if (parcel.get("bedrooms") or 0) < f["min_bedrooms"]:
        fails.append(f"bedrooms:{parcel.get('bedrooms')}")

    if f.get("require_absentee", True):
        same = _norm_addr(parcel.get("situs_address")) == \
            _norm_addr(parcel.get("owner_mailing_address"))
        state = (parcel.get("owner_mailing_state") or "").upper()
        out_of_state = state and state != f["property_state"]
        if same and not (f.get("out_of_state_always_qualifies")
                         and out_of_state):
            fails.append("owner_occupied")

    yrs = _years_owned(parcel.get("ownership_start_date")
                       or parcel.get("last_sale_date"))
    if yrs is None or yrs < f["min_years_owned"]:
        fails.append(f"tenure:{yrs}")

    if f.get("exclude_if_listed", True):
        key = _norm_addr(parcel.get("situs_address"))
        if key and key in listed_addrs:
            fails.append("currently_listed")

    if f.get("exclude_if_active_str", True) and str_points:
        plat, plon = parcel.get("latitude"), parcel.get("longitude")
        if plat and plon:
            r = f["str_match_radius_miles"]
            if any(haversine_miles(plat, plon, slat, slon) <= r
                   for slat, slon in str_points):
                fails.append("active_str")

    ent = _entity_problem(parcel.get("owner_name"), f)
    if ent:
        fails.append(ent)

    return fails


def run_filter() -> dict:
    f = filters()
    mkts = markets()["markets"]
    stamp = datetime.utcnow().isoformat()
    counts: dict[str, dict] = {}

    with connect() as conn:
        listed = {
            _norm_addr(r["address"])
            for r in conn.execute("SELECT address FROM listings_active")
            if r["address"]
        }
        skipped = {
            r["parcel_id"]
            for r in conn.execute(
                "SELECT parcel_id FROM decisions WHERE decision='skip'")
        }

        for slug, market in mkts.items():
            str_pts = [
                (r["latitude"], r["longitude"])
                for r in conn.execute(
                    "SELECT latitude,longitude FROM listings_str "
                    "WHERE market=? AND latitude IS NOT NULL", (slug,))
            ]
            passed = total = 0
            for p in conn.execute("SELECT * FROM parcels WHERE market=?",
                                  (slug,)):
                parcel = dict(p)
                total += 1
                if parcel["id"] in skipped:
                    fails = ["skipped_by_owner"]
                else:
                    fails = evaluate(parcel, market, f, listed, str_pts)
                ok = len(fails) == 0
                passed += ok
                conn.execute(
                    "INSERT INTO candidates "
                    "(parcel_id,market,passed,filter_reasons,created_at) "
                    "VALUES (?,?,?,?,?) "
                    "ON CONFLICT(parcel_id) DO UPDATE SET "
                    "passed=excluded.passed, "
                    "filter_reasons=excluded.filter_reasons",
                    (parcel["id"], slug, int(ok), json.dumps(fails), stamp),
                )
            counts[slug] = {"parcels": total, "passed": passed}
            log.info(f"[filter] {market['name']}: {passed}/{total} pass buy-box")

    return counts
