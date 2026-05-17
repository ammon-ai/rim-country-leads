"""Stage 3: STR viability score (0-100). Writes the `scores` table.

`score_candidate()` is pure and unit-tested. Component maxes come from
config/scoring.yaml and must sum to 100.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime

from src.config import markets, scoring
from src.log import get_logger
from src.pipeline.db import connect
from src.pipeline.filter import _years_owned
from src.scrapers.base import haversine_miles

log = get_logger("ingest")


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _location(parcel: dict, market: dict, cfg: dict) -> tuple[float, str]:
    c = cfg["components"]["location"]
    plat, plon = parcel.get("latitude"), parcel.get("longitude")
    if not plat or not plon:
        return 0.0, "no parcel coordinates"
    best_frac, best_name = 0.0, "none"
    for d in market.get("demand_drivers", []):
        dist = haversine_miles(plat, plon, d["lat"], d["lon"])
        prox = _clamp((c["far_miles"] - dist) /
                      (c["far_miles"] - c["near_miles"]))
        frac = prox * d.get("weight", 1.0)
        if frac > best_frac:
            best_frac, best_name = frac, d["name"]
            best_dist = dist
    pts = round(best_frac * c["max_points"], 1)
    if best_frac == 0.0:
        return 0.0, "far from all demand drivers"
    return pts, f"{best_dist:.1f} mi from {best_name}"


def _lot(parcel: dict, cfg: dict) -> tuple[float, str]:
    c = cfg["components"]["lot"]
    acres = parcel.get("lot_acres") or 0.0
    acre_frac = _clamp(acres / c["acres_full_points_at"])
    privacy = c["privacy_neutral_fraction"]
    frac = c["acres_share"] * acre_frac + (1 - c["acres_share"]) * privacy
    return (round(frac * c["max_points"], 1),
            f"{acres:.2f} ac (privacy proxy {privacy:.0%})")


def _comp_rent(comps: list[dict], cfg: dict) -> tuple[float, str, float, int]:
    c = cfg["components"]["comp_rent"]
    if not comps:
        return 0.0, "no nearby STR comps", 0.0, 0
    revs, adrs = [], []
    for cm in comps:
        adr = cm.get("nightly_rate")
        if not adr:
            continue
        occ = cm.get("occupancy") or c["default_occupancy"]
        revs.append(adr * 365 * occ)
        adrs.append(adr)
    if not revs:
        return 0.0, f"{len(comps)} comps, no rates", 0.0, len(comps)
    rev = statistics.median(revs)
    adr = statistics.median(adrs)
    rev_frac = _clamp((rev - c["revenue_floor"]) /
                      (c["revenue_ceiling"] - c["revenue_floor"]))
    conf = _clamp(len(revs) / c["min_comps_for_full_confidence"])
    pts = round(rev_frac * conf * c["max_points"], 1)
    return (pts,
            f"~${adr:.0f} ADR, ~${rev:,.0f}/yr from {len(revs)} comps",
            round(adr, 2), len(comps))


def _friability(parcel: dict, cfg: dict) -> tuple[float, str]:
    c = cfg["components"]["friability"]
    yrs = _years_owned(parcel.get("ownership_start_date")
                       or parcel.get("last_sale_date")) or 0
    tenure_frac = _clamp(yrs / c["tenure_years_full_points_at"])

    state = (parcel.get("owner_mailing_state") or "").upper()
    if state and state != "AZ":
        abs_frac = 1.0
    elif (_norm := parcel.get("owner_mailing_city")) and \
            _norm != parcel.get("situs_city"):
        abs_frac = 0.5
    else:
        abs_frac = 0.2

    no_refi = 0.0 if parcel.get("recent_refi") else 1.0
    frac = (c["tenure_share"] * tenure_frac +
            c["absentee_share"] * abs_frac +
            c["no_refi_share"] * no_refi)
    return (round(frac * c["max_points"], 1),
            f"{yrs:.0f} yrs owned, absentee {abs_frac:.0%}, "
            f"{'no ' if no_refi else ''}refi")


def score_candidate(parcel: dict, market: dict, comps: list[dict],
                    cfg: dict | None = None) -> dict:
    cfg = cfg or scoring()
    loc, loc_r = _location(parcel, market, cfg)
    lot, lot_r = _lot(parcel, cfg)
    cr, cr_r, adr, ncomp = _comp_rent(comps, cfg)
    fr, fr_r = _friability(parcel, cfg)
    total = round(loc + lot + cr + fr, 1)
    return {
        "location_score": loc,
        "lot_score": lot,
        "comp_rent_score": cr,
        "friability_score": fr,
        "total_score": total,
        "comp_adr": adr,
        "comp_count": ncomp,
        "reasoning": {
            "location": loc_r, "lot": lot_r,
            "comp_rent": cr_r, "friability": fr_r,
        },
    }


def run_score() -> dict:
    cfg = scoring()
    mkts = markets()["markets"]
    radius = cfg["components"]["comp_rent"]["comp_radius_miles"]
    stamp = datetime.utcnow().isoformat()
    out: dict[str, int] = {}

    with connect() as conn:
        for slug, market in mkts.items():
            str_rows = [
                dict(r) for r in conn.execute(
                    "SELECT latitude,longitude,nightly_rate,occupancy "
                    "FROM listings_str WHERE market=?", (slug,))
            ]
            scored = 0
            for c in conn.execute(
                "SELECT c.id cid, p.* FROM candidates c "
                "JOIN parcels p ON p.id=c.parcel_id "
                "WHERE c.market=? AND c.passed=1", (slug,)
            ):
                parcel = dict(c)
                cid = parcel.pop("cid")
                comps = _nearby(parcel, str_rows, radius)
                s = score_candidate(parcel, market, comps, cfg)
                conn.execute(
                    "INSERT INTO scores (candidate_id,location_score,"
                    "lot_score,comp_rent_score,friability_score,total_score,"
                    "comp_adr,comp_count,reasoning,scored_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(candidate_id) DO UPDATE SET "
                    "location_score=excluded.location_score,"
                    "lot_score=excluded.lot_score,"
                    "comp_rent_score=excluded.comp_rent_score,"
                    "friability_score=excluded.friability_score,"
                    "total_score=excluded.total_score,"
                    "comp_adr=excluded.comp_adr,"
                    "comp_count=excluded.comp_count,"
                    "reasoning=excluded.reasoning,scored_at=excluded.scored_at",
                    (cid, s["location_score"], s["lot_score"],
                     s["comp_rent_score"], s["friability_score"],
                     s["total_score"], s["comp_adr"], s["comp_count"],
                     json.dumps(s["reasoning"]), stamp),
                )
                scored += 1
            out[slug] = scored
            log.info(f"[score] {market['name']}: {scored} scored")
    return out


def _nearby(parcel: dict, str_rows: list[dict], radius: float) -> list[dict]:
    plat, plon = parcel.get("latitude"), parcel.get("longitude")
    if not plat or not plon:
        return []
    near = []
    for r in str_rows:
        if r["latitude"] and r["longitude"] and \
                haversine_miles(plat, plon, r["latitude"],
                                r["longitude"]) <= radius:
            near.append(r)
    return near
