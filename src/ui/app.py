"""Review dashboard.  Launch:  uv run streamlit run src/ui/app.py

One tab per market. Each card shows the parcel, owner, score breakdown
and comp ADR, with Outreach / Skip / Hold / Note actions. Skip persists
in `decisions` so the parcel is dropped from future filter runs.
"""
from __future__ import annotations

import json
from datetime import datetime

import streamlit as st

from src.config import markets, scoring
from src.pipeline.db import connect, init_db

st.set_page_config(page_title="Rim Country Leads", layout="wide")
init_db()
THRESH = scoring()["review_threshold"]


def _decide(parcel_id: int, decision: str, note: str | None = None) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO decisions (parcel_id,decision,note,decided_at) "
            "VALUES (?,?,?,?) ON CONFLICT(parcel_id) DO UPDATE SET "
            "decision=excluded.decision, note=COALESCE(excluded.note,note), "
            "decided_at=excluded.decided_at",
            (parcel_id, decision, note, datetime.utcnow().isoformat()),
        )
        if decision == "outreach":
            exists = conn.execute(
                "SELECT 1 FROM outreach_log o JOIN candidates c "
                "ON c.id=o.candidate_id WHERE c.parcel_id=?",
                (parcel_id,)).fetchone()
            if not exists:
                cid = conn.execute(
                    "SELECT id FROM candidates WHERE parcel_id=?",
                    (parcel_id,)).fetchone()
                if cid:
                    conn.execute(
                        "INSERT INTO outreach_log "
                        "(candidate_id,channel,status,created_at) "
                        "VALUES (?,?,?,?)",
                        (cid["id"], "print", "drafted",
                         datetime.utcnow().isoformat()))


def _maps_link(addr: str | None, lat, lon) -> str:
    if lat and lon:
        return f"https://www.google.com/maps/@{lat},{lon},18z/data=!3m1!1e3"
    q = (addr or "").replace(" ", "+")
    return f"https://www.google.com/maps/search/?api=1&query={q}"


st.title("AZ Rim Country — Off-Market STR Candidates")

mkts = markets()["markets"]
if not markets().get("verified"):
    st.warning("markets.yaml is UNVERIFIED — run "
               "`uv run python -m src.cli verify` "
               "for trustworthy zips/boundaries.")

tabs = st.tabs([m["name"] for m in mkts.values()])

for tab, (slug, market) in zip(tabs, mkts.items()):
    with tab:
        with connect() as conn:
            rows = conn.execute(
                "SELECT p.*, s.total_score, s.location_score, s.lot_score, "
                "s.comp_rent_score, s.friability_score, s.comp_adr, "
                "s.reasoning, r.rank, c.id cid, d.decision "
                "FROM rankings r "
                "JOIN candidates c ON c.id=r.candidate_id "
                "JOIN parcels p ON p.id=c.parcel_id "
                "JOIN scores s ON s.candidate_id=c.id "
                "LEFT JOIN decisions d ON d.parcel_id=p.id "
                "WHERE r.market=? ORDER BY r.rank", (slug,)
            ).fetchall()

        st.caption(f"{len(rows)} ranked candidates")
        for row in rows:
            r = dict(row)
            decided = r.get("decision")
            badge = f" · `{decided}`" if decided else ""
            score = r["total_score"] or 0
            flag = "" if score >= THRESH else " · low-priority"
            head = (f"#{r['rank']}  {r.get('situs_address') or '(no address)'}"
                    f"  —  score {score:.0f}{flag}{badge}")
            with st.expander(head, expanded=False):
                c1, c2 = st.columns([3, 2])
                with c1:
                    st.markdown(
                        f"**Owner:** {r.get('owner_name') or '—'}  \n"
                        f"**Mailing:** {r.get('owner_mailing_address') or '—'}, "
                        f"{r.get('owner_mailing_city') or ''} "
                        f"{r.get('owner_mailing_state') or ''} "
                        f"{r.get('owner_mailing_zip') or ''}  \n"
                        f"**Type:** {r.get('property_type') or '?'} · "
                        f"{r.get('improvement_sqft') or '?'} sqft · "
                        f"{r.get('bedrooms') or '?'} bd / "
                        f"{r.get('bathrooms') or '?'} ba · "
                        f"{r.get('lot_acres') or '?'} ac  \n"
                        f"**Last sale:** "
                        f"{r.get('last_sale_price') or '—'} on "
                        f"{r.get('last_sale_date') or '—'} · "
                        f"**Assessed:** {r.get('assessed_value') or '—'}  \n"
                        f"[Satellite view]"
                        f"({_maps_link(r.get('situs_address'), r.get('latitude'), r.get('longitude'))})"
                    )
                with c2:
                    reasoning = json.loads(r.get("reasoning") or "{}")
                    st.markdown(
                        f"**Location** {r['location_score']:.0f}/40 — "
                        f"{reasoning.get('location','')}  \n"
                        f"**Lot** {r['lot_score']:.0f}/20 — "
                        f"{reasoning.get('lot','')}  \n"
                        f"**Comp rent** {r['comp_rent_score']:.0f}/25 — "
                        f"{reasoning.get('comp_rent','')}  \n"
                        f"**Friability** {r['friability_score']:.0f}/15 — "
                        f"{reasoning.get('friability','')}")
                    if r.get("comp_adr"):
                        st.metric("Comp ADR", f"${r['comp_adr']:.0f}")

                b = st.columns(4)
                pid = r["id"]
                if b[0].button("Mark for Outreach", key=f"o{pid}"):
                    _decide(pid, "outreach")
                    st.rerun()
                if b[1].button("Skip", key=f"s{pid}"):
                    _decide(pid, "skip")
                    st.rerun()
                if b[2].button("Hold", key=f"h{pid}"):
                    _decide(pid, "hold")
                    st.rerun()
                with b[3].popover("Add Note"):
                    note = st.text_area("Note", key=f"n{pid}")
                    if st.button("Save note", key=f"sn{pid}"):
                        _decide(pid, decided or "hold", note)
                        st.rerun()
