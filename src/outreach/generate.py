"""Generate (and optionally mail) outreach letters.

  uv run python -m src.outreach.generate         # draft + build PDF (print mode)
  uv run python -m src.outreach.generate --send  # ALSO mail via Lob (needs key)

Safe by default: it draws ONLY candidates the owner marked 'outreach' in
the UI, drafting calls Claude (a paid API) so it asks for confirmation
first, and it never mails anything unless --send AND a separate explicit
confirmation are given.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from src.log import console
from src.pipeline.db import connect, init_db


def _pending() -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT o.id oid, c.id cid, p.* "
            "FROM outreach_log o "
            "JOIN candidates c ON c.id=o.candidate_id "
            "JOIN parcels p ON p.id=c.parcel_id "
            "JOIN decisions d ON d.parcel_id=p.id "
            "WHERE d.decision='outreach' AND o.status='drafted'"
        ).fetchall()
    return [dict(r) for r in rows]


def _confirm(msg: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    return input(f"{msg} [y/N] ").strip().lower() == "y"


def generate(send: bool = False, assume_yes: bool = False) -> None:
    init_db()
    pending = _pending()
    if not pending:
        console.print("[yellow]No candidates marked for outreach. "
                       "Mark some in the dashboard first.[/]")
        return

    console.print(f"{len(pending)} candidate(s) marked for outreach.")
    for p in pending:
        console.print(f"  · {p.get('owner_name')} — "
                       f"{p.get('situs_address')} ({p.get('market')})")

    if not _confirm(
            f"Draft {len(pending)} letters with Claude (paid API call)?",
            assume_yes):
        console.print("[yellow]Aborted. No API calls made.[/]")
        return

    from src.outreach.letters import draft_letter
    from src.outreach.pdf import build_pdf
    from src.config import markets

    mkt_names = {s: m["name"] for s, m in markets()["markets"].items()}
    letters, stamp = [], datetime.now(timezone.utc).isoformat()
    for p in pending:
        try:
            body = draft_letter(p, mkt_names.get(p["market"], p["market"]))
        except Exception as exc:
            console.print(f"[red]draft failed for {p.get('owner_name')}: "
                           f"{exc}[/]")
            continue
        letters.append({
            "oid": p["oid"],
            "owner": p.get("owner_name"),
            "mail_lines": [
                p.get("owner_mailing_address") or "",
                f"{p.get('owner_mailing_city') or ''} "
                f"{p.get('owner_mailing_state') or ''} "
                f"{p.get('owner_mailing_zip') or ''}".strip(),
            ],
            "body": body,
        })

    if not letters:
        console.print("[red]No letters drafted.[/]")
        return

    pdf_path = build_pdf(letters)
    console.print(f"[green]PDF written:[/] {pdf_path}")

    with connect() as conn:
        for L in letters:
            conn.execute(
                "UPDATE outreach_log SET letter_path=?, channel='print' "
                "WHERE id=?", (str(pdf_path), L["oid"]))

    if not send:
        console.print("Print mode. Review the PDF, then mail by hand. "
                       "Use --send to mail via Lob.")
        return

    from src.outreach.lob import is_enabled, send_letter
    if not is_enabled():
        console.print("[yellow]--send given but LOB_API_KEY not set. "
                       "Skipping mail; PDF still produced.[/]")
        return
    if not _confirm(f"REALLY mail {len(letters)} physical letters via Lob "
                    f"(costs money, irreversible)?", assume_yes):
        console.print("[yellow]Mail step aborted by user.[/]")
        return

    with connect() as conn:
        for L in letters:
            try:
                resp = send_letter(L["owner"], L["mail_lines"], L["body"])
                conn.execute(
                    "UPDATE outreach_log SET channel='lob', status='sent', "
                    "sent_at=? WHERE id=?", (stamp, L["oid"]))
                console.print(f"[green]sent[/] {L['owner']} "
                               f"({resp.get('id','?')})")
            except Exception as exc:
                console.print(f"[red]Lob send failed for {L['owner']}: "
                               f"{exc}[/]")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.outreach.generate")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    generate(send=a.send, assume_yes=a.yes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
