"""Stage 4: rank passing+scored candidates per market. Writes `rankings`."""
from __future__ import annotations

from datetime import date

from src.config import markets, scoring
from src.log import get_logger
from src.pipeline.db import connect

log = get_logger("ingest")


def run_rank() -> dict:
    top_n = scoring()["top_n_per_market"]
    run_date = date.today().isoformat()
    out: dict[str, int] = {}

    with connect() as conn:
        conn.execute("DELETE FROM rankings WHERE run_date=?", (run_date,))
        for slug, market in markets()["markets"].items():
            ranked = conn.execute(
                "SELECT c.id cid, s.total_score ts "
                "FROM candidates c JOIN scores s ON s.candidate_id=c.id "
                "WHERE c.market=? AND c.passed=1 "
                "ORDER BY s.total_score DESC LIMIT ?",
                (slug, top_n),
            ).fetchall()
            for i, row in enumerate(ranked, 1):
                conn.execute(
                    "INSERT INTO rankings "
                    "(market,candidate_id,rank,total_score,run_date) "
                    "VALUES (?,?,?,?,?)",
                    (slug, row["cid"], i, row["ts"], run_date),
                )
            out[slug] = len(ranked)
            log.info(f"[rank] {market['name']}: top {len(ranked)}")
    return out
