"""Personalized letter drafting via Claude.

One short, plainspoken, handwritten-style letter per candidate that
references one concrete attribute of the property. No jargon, one ask.
"""
from __future__ import annotations

import os

from anthropic import Anthropic

from src.config import env

SYSTEM = (
    "You write short, warm, plainspoken letters from one person to a "
    "homeowner. Never sound like a realtor or an investor mailer. No "
    "jargon, no 'I buy houses', no ALL CAPS, no exclamation spam. 120-160 "
    "words. Reference the one specific property detail you are given so it "
    "is obviously not a form letter. Exactly one ask: if they ever think "
    "about selling, they can reach out directly — no commissions, no "
    "pressure. Plain paragraphs, no bullet points, no subject line."
)


def _attribute(parcel: dict) -> str:
    acres = parcel.get("lot_acres")
    street = (parcel.get("situs_address") or "").strip()
    city = parcel.get("situs_city") or ""
    if acres and acres >= 0.5:
        return f"the roughly {acres:.2f}-acre lot on {street or city}"
    if street:
        return f"the place on {street}"
    return f"the property in {city}"


def draft_letter(parcel: dict, market_name: str) -> str:
    key = env("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY missing. Copy .env.example to .env and set it.")
    client = Anthropic(api_key=key)
    model = env("ANTHROPIC_MODEL", "claude-sonnet-4-6")

    owner = parcel.get("owner_name") or "there"
    prompt = (
        f"Write the letter.\n"
        f"Recipient (owner name as on record): {owner}\n"
        f"Property area / market: {market_name}\n"
        f"Specific detail to reference naturally: {_attribute(parcel)}\n"
        f"Sender: {env('OWNER_NAME', 'Ammon Curtis')}\n"
        f"Do not include the address block or signature line; only the "
        f"letter body paragraphs."
    )
    msg = client.messages.create(
        model=model,
        max_tokens=600,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    body = "".join(b.text for b in msg.content if b.type == "text").strip()
    return _sign(body)


def _sign(body: str) -> str:
    name = env("OWNER_NAME", "Ammon Curtis")
    phone = env("OWNER_PHONE", "")
    email = env("OWNER_EMAIL", "")
    return f"{body}\n\nWarmly,\n{name}\n{phone}\n{email}"


def return_address() -> list[str]:
    return [
        env("OWNER_NAME", "Ammon Curtis"),
        env("OWNER_ADDRESS_LINE1", ""),
        env("OWNER_ADDRESS_LINE2", ""),
    ]
