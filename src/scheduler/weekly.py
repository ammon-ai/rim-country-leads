"""Long-running weekly refresh daemon (kept alive by launchd).

Runs the full refresh every Sunday 06:00 local. Appends a one-line
summary to logs/weekly.log and, if the macOS `mail` command and
OWNER_EMAIL are available, emails the summary (best effort; a log line
is acceptable for v1 per the brief).
"""
from __future__ import annotations

import shutil
import subprocess
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from src.config import LOG_DIR, env
from src.log import get_logger

log = get_logger("weekly")


def _summarize(summary: dict) -> str:
    flt = summary.get("filter", {})
    parts = [f"{k}:{v.get('passed', 0)}/{v.get('parcels', 0)}"
             for k, v in flt.items()]
    status = "partial" if summary.get("ingest", {}).get("partial") else "ok"
    return f"[{status}] " + "  ".join(parts)


def _email(text: str) -> None:
    to = env("OWNER_EMAIL")
    if not to or not shutil.which("mail"):
        return
    try:
        subprocess.run(["mail", "-s", "Rim Country weekly refresh", to],
                       input=text.encode(), timeout=30, check=False)
    except Exception as exc:
        log.warning(f"email skipped: {exc}")


def job() -> None:
    from src.pipeline.run import refresh
    log.info("weekly refresh starting")
    try:
        summary = refresh()
        line = f"{datetime.now().isoformat()} {_summarize(summary)}"
    except Exception as exc:
        line = f"{datetime.now().isoformat()} [error] {exc}"
        log.error(line)
    with (LOG_DIR / "weekly.log").open("a") as fh:
        fh.write(line + "\n")
    _email(line)
    log.info("weekly refresh done")


def main() -> None:
    sched = BlockingScheduler(timezone="America/Phoenix")
    sched.add_job(job, CronTrigger(day_of_week="sun", hour=6, minute=0))
    log.info("scheduler up — next run Sunday 06:00 America/Phoenix")
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
