"""Lob physical-mail integration.

Built but inactive for v1. Only used when LOB_API_KEY is set AND the
owner explicitly runs `outreach --send` AND confirms the batch. Uses the
Lob letters API over httpx (no extra dependency).
"""
from __future__ import annotations

import base64

import httpx

from src.config import env
from src.outreach.letters import return_address

_API = "https://api.lob.com/v1/letters"


def is_enabled() -> bool:
    return bool(env("LOB_API_KEY"))


def send_letter(to_name: str, to_lines: list[str], body: str) -> dict:
    """Send one letter via Lob. Raises on HTTP error."""
    key = env("LOB_API_KEY")
    if not key:
        raise RuntimeError("LOB_API_KEY not set")

    ret = [x for x in return_address() if x]
    addr1 = to_lines[0] if to_lines else ""
    citystate = to_lines[1] if len(to_lines) > 1 else ""
    html = "<html><body style='font-family:serif;font-size:12pt'>" + \
        "".join(f"<p>{p}</p>" for p in body.split("\n") if p.strip()) + \
        "</body></html>"

    data = {
        "description": "Rim Country off-market outreach",
        "to[name]": to_name,
        "to[address_line1]": addr1,
        "to[address_city]": citystate.split(",")[0] if "," in citystate else citystate,
        "to[address_state]": "AZ",
        "from[name]": ret[0] if ret else "",
        "from[address_line1]": ret[1] if len(ret) > 1 else "",
        "color": "false",
        "file": html,
    }
    auth = base64.b64encode(f"{key}:".encode()).decode()
    resp = httpx.post(_API, data=data,
                      headers={"Authorization": f"Basic {auth}"},
                      timeout=30)
    resp.raise_for_status()
    return resp.json()
