"""SQLite layer: connection, hand-rolled migrations, small helpers.

Schema is versioned via the `schema_version` table. To change the schema,
append a new entry to MIGRATIONS; `init_db()` applies any not yet run.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from src.config import DB_PATH

# Ordered list of (version, SQL). Never edit a shipped migration; append.
MIGRATIONS: list[tuple[int, str]] = [
    (1, """
    CREATE TABLE parcels (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        county TEXT NOT NULL,
        parcel_number TEXT NOT NULL,
        market TEXT NOT NULL,
        situs_address TEXT,
        situs_city TEXT,
        situs_zip TEXT,
        owner_name TEXT,
        owner_mailing_address TEXT,
        owner_mailing_city TEXT,
        owner_mailing_state TEXT,
        owner_mailing_zip TEXT,
        property_type_raw TEXT,
        property_type TEXT,
        year_built INTEGER,
        improvement_sqft INTEGER,
        lot_acres REAL,
        bedrooms INTEGER,
        bathrooms REAL,
        last_sale_date TEXT,
        last_sale_price REAL,
        assessed_value REAL,
        ownership_start_date TEXT,
        latitude REAL,
        longitude REAL,
        recent_refi INTEGER DEFAULT 0,
        scraped_at TEXT NOT NULL,
        UNIQUE(county, parcel_number)
    );

    CREATE TABLE listings_active (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL,            -- zillow | realtor
        market TEXT NOT NULL,
        address TEXT,
        zip TEXT,
        price REAL,
        beds INTEGER,
        baths REAL,
        url TEXT,
        latitude REAL,
        longitude REAL,
        scraped_at TEXT NOT NULL,
        UNIQUE(source, url)
    );

    CREATE TABLE listings_str (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL,            -- airbnb | vrbo
        market TEXT NOT NULL,
        listing_id TEXT,
        title TEXT,
        latitude REAL,
        longitude REAL,
        nightly_rate REAL,
        beds INTEGER,
        baths REAL,
        sleeps INTEGER,
        review_count INTEGER,
        occupancy REAL,
        url TEXT,
        scraped_at TEXT NOT NULL,
        UNIQUE(source, listing_id)
    );

    CREATE TABLE candidates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        parcel_id INTEGER NOT NULL REFERENCES parcels(id),
        market TEXT NOT NULL,
        passed INTEGER NOT NULL,
        filter_reasons TEXT,             -- json list of failed-rule strings
        created_at TEXT NOT NULL,
        UNIQUE(parcel_id)
    );

    CREATE TABLE scores (
        candidate_id INTEGER PRIMARY KEY REFERENCES candidates(id),
        location_score REAL,
        lot_score REAL,
        comp_rent_score REAL,
        friability_score REAL,
        total_score REAL,
        comp_adr REAL,
        comp_count INTEGER,
        reasoning TEXT,                  -- json
        scored_at TEXT NOT NULL
    );

    CREATE TABLE rankings (
        market TEXT NOT NULL,
        candidate_id INTEGER NOT NULL REFERENCES candidates(id),
        rank INTEGER NOT NULL,
        total_score REAL,
        run_date TEXT NOT NULL,
        PRIMARY KEY (market, candidate_id, run_date)
    );

    CREATE TABLE decisions (
        parcel_id INTEGER PRIMARY KEY REFERENCES parcels(id),
        decision TEXT NOT NULL,          -- outreach | skip | hold
        note TEXT,
        decided_at TEXT NOT NULL
    );

    CREATE TABLE outreach_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        candidate_id INTEGER NOT NULL REFERENCES candidates(id),
        channel TEXT NOT NULL,           -- print | lob
        letter_path TEXT,
        sent_at TEXT,
        response_received_at TEXT,
        response_summary TEXT,
        status TEXT NOT NULL,            -- drafted | sent | responded | dead
        created_at TEXT NOT NULL
    );

    CREATE TABLE runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        status TEXT NOT NULL,            -- running | ok | partial | error
        partial INTEGER DEFAULT 0,
        summary TEXT
    );

    CREATE INDEX idx_parcels_market ON parcels(market);
    CREATE INDEX idx_listings_str_market ON listings_str(market);
    CREATE INDEX idx_listings_active_market ON listings_active(market);
    CREATE INDEX idx_candidates_market ON candidates(market);
    """),
]


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> int:
    """Create the schema_version table and apply pending migrations."""
    with connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
        current = row["v"] or 0
        for version, sql in MIGRATIONS:
            if version > current:
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_version (version, applied_at) "
                    "VALUES (?, datetime('now'))",
                    (version,),
                )
                current = version
        return current


def upsert_parcel(conn: sqlite3.Connection, row: dict) -> None:
    cols = [
        "county", "parcel_number", "market", "situs_address", "situs_city",
        "situs_zip", "owner_name", "owner_mailing_address", "owner_mailing_city",
        "owner_mailing_state", "owner_mailing_zip", "property_type_raw",
        "property_type", "year_built", "improvement_sqft", "lot_acres",
        "bedrooms", "bathrooms", "last_sale_date", "last_sale_price",
        "assessed_value", "ownership_start_date", "latitude", "longitude",
        "recent_refi", "scraped_at",
    ]
    values = [row.get(c) for c in cols]
    placeholders = ",".join("?" * len(cols))
    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "parcel_number")
    conn.execute(
        f"INSERT INTO parcels ({','.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT(county, parcel_number) DO UPDATE SET {updates}",
        values,
    )


def jdump(obj) -> str:
    return json.dumps(obj, default=str)
