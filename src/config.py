"""Paths, env, and YAML config loading. Single source of truth for layout."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
OUTREACH_DIR = DATA_DIR / "outreach"
LOG_DIR = ROOT / "logs"
DB_PATH = DATA_DIR / "leads.db"

load_dotenv(ROOT / ".env")

for _d in (DATA_DIR, RAW_DIR, OUTREACH_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _load_yaml(name: str) -> dict:
    path = CONFIG_DIR / name
    with path.open() as fh:
        return yaml.safe_load(fh)


@lru_cache(maxsize=None)
def markets() -> dict:
    return _load_yaml("markets.yaml")


@lru_cache(maxsize=None)
def filters() -> dict:
    return _load_yaml("filters.yaml")


@lru_cache(maxsize=None)
def scoring() -> dict:
    return _load_yaml("scoring.yaml")


def market_items() -> list[tuple[str, dict]]:
    """[(slug, market_dict), ...] in config order."""
    return list(markets()["markets"].items())


def env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(key, default)


def is_verified() -> bool:
    return bool(markets().get("verified"))
