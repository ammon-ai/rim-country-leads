"""Full refresh orchestrator: ingest -> filter -> score -> rank.

Never crashes the pipeline on a single source failure; records the run
and prints a terse Rich summary the owner actually reads.
"""
from __future__ import annotations

from datetime import datetime, timezone

from rich.panel import Panel
from rich.table import Table

from src.config import is_verified, markets
from src.log import console, get_logger
from src.pipeline.db import connect, init_db, jdump
from src.pipeline.filter import run_filter
from src.pipeline.ingest import run_ingest
from src.pipeline.rank import run_rank
from src.pipeline.score import run_score

log = get_logger("ingest")


def _start_run() -> int:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO runs (started_at,status) VALUES (?, 'running')",
            (datetime.now(timezone.utc).isoformat(),),
        )
        return cur.lastrowid


def _finish_run(run_id: int, status: str, partial: bool, summary: dict) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE runs SET finished_at=?, status=?, partial=?, summary=? "
            "WHERE id=?",
            (datetime.now(timezone.utc).isoformat(), status,
             int(partial), jdump(summary), run_id),
        )


def refresh() -> dict:
    init_db()
    run_id = _start_run()
    summary: dict = {}

    if not is_verified():
        console.print(Panel.fit(
            "[bold yellow]markets.yaml is UNVERIFIED.[/]\n"
            "Zips/boundaries are still the brief's guesses. Run\n"
            "  [cyan]python -m src.cli verify[/]\n"
            "before trusting these results.",
            border_style="yellow"))

    try:
        ing = run_ingest()
        summary["ingest"] = ing
        summary["filter"] = run_filter()
        summary["score"] = run_score()
        summary["rank"] = run_rank()
        status = "partial" if ing["partial"] else "ok"
    except Exception as exc:  # orchestration-level failure only
        log.error(f"[refresh] fatal: {exc}")
        _finish_run(run_id, "error", True, {"error": str(exc)})
        raise

    _finish_run(run_id, status, ing["partial"], summary)
    _print_summary(summary, status)
    return summary


def _print_summary(summary: dict, status: str) -> None:
    blocked = summary["ingest"].get("blocked", [])
    t = Table(title="Rim Country Leads — refresh summary", show_lines=False)
    t.add_column("Market")
    t.add_column("Parcels", justify="right")
    t.add_column("Buy-box", justify="right")
    t.add_column("Ranked", justify="right")
    t.add_column("Top 5 (score)")

    flt = summary.get("filter", {})
    with connect() as conn:
        for slug, market in markets()["markets"].items():
            rows = conn.execute(
                "SELECT p.situs_address a, s.total_score ts "
                "FROM rankings r JOIN candidates c ON c.id=r.candidate_id "
                "JOIN parcels p ON p.id=c.parcel_id "
                "JOIN scores s ON s.candidate_id=c.id "
                "WHERE r.market=? ORDER BY r.rank LIMIT 5", (slug,)
            ).fetchall()
            top5 = "  ".join(
                f"{(r['a'] or '?')[:22]} ({r['ts']:.0f})" for r in rows
            ) or "—"
            fc = flt.get(slug, {})
            t.add_row(market["name"], str(fc.get("parcels", 0)),
                      str(fc.get("passed", 0)),
                      str(summary.get("rank", {}).get(slug, 0)), top5)
    console.print(t)

    if blocked:
        console.print(Panel.fit(
            "[bold yellow]Sources blocked / partial:[/] "
            + ", ".join(blocked) +
            "\nThese hit anti-bot walls. Data for them is incomplete.\n"
            "Decide whether to buy a paid feed for those layers.",
            border_style="yellow"))
    console.print(f"[bold]Status:[/] {status}")
