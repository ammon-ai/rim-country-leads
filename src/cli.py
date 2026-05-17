"""Single command surface:  uv run python -m src.cli <command>

  verify     confirm zips/boundaries (run this once on the Mac first)
  refresh    full pull -> filter -> score -> rank across all 5 markets
  ingest     scrapers only
  filter     re-apply buy-box on existing parcels
  score      re-score passing candidates
  rank       rebuild ranked lists
  outreach   generate letters for marked candidates (see its own flags)
  ui         launch the Streamlit dashboard
"""
from __future__ import annotations

import argparse
import sys

from src.log import console


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m src.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("verify", "refresh", "ingest", "filter", "score",
                 "rank", "ui"):
        sub.add_parser(name)
    op = sub.add_parser("outreach")
    op.add_argument("--send", action="store_true",
                    help="mail via Lob instead of print-only (needs approval)")
    op.add_argument("--yes", action="store_true",
                    help="skip the per-batch confirmation prompt")

    args = p.parse_args(argv)

    if args.cmd == "verify":
        from src.scrapers.verify import verify_all
        r = verify_all()
        console.print(r)
        console.print("[green]verified[/]" if r["all_verified"]
                       else "[yellow]some markets unverified — see above[/]")
        return 0

    if args.cmd == "refresh":
        from src.pipeline.run import refresh
        refresh()
        return 0

    if args.cmd in ("ingest", "filter", "score", "rank"):
        from src.pipeline.db import init_db
        init_db()
        mod = {
            "ingest": ("src.pipeline.ingest", "run_ingest"),
            "filter": ("src.pipeline.filter", "run_filter"),
            "score": ("src.pipeline.score", "run_score"),
            "rank": ("src.pipeline.rank", "run_rank"),
        }[args.cmd]
        fn = getattr(__import__(mod[0], fromlist=[mod[1]]), mod[1])
        console.print(fn())
        return 0

    if args.cmd == "ui":
        import subprocess
        from src.config import ROOT
        return subprocess.call(
            ["streamlit", "run", str(ROOT / "src" / "ui" / "app.py")])

    if args.cmd == "outreach":
        from src.outreach.generate import generate
        generate(send=args.send, assume_yes=args.yes)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
