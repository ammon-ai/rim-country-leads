from src.pipeline.db import connect, init_db, upsert_parcel


def test_init_db_idempotent_and_versioned():
    assert init_db() >= 1
    assert init_db() >= 1  # second call is a no-op, no error
    with connect() as conn:
        tables = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    for t in ("parcels", "candidates", "scores", "rankings",
              "decisions", "outreach_log", "runs", "schema_version"):
        assert t in tables


def test_upsert_parcel_is_idempotent():
    init_db()
    row = {
        "county": "Coconino", "parcel_number": "TEST-001",
        "market": "forest_lakes", "situs_address": "1 Test Rd",
        "improvement_sqft": 1500, "scraped_at": "2026-01-01T00:00:00",
    }
    with connect() as conn:
        upsert_parcel(conn, row)
        upsert_parcel(conn, {**row, "improvement_sqft": 1600})
    with connect() as conn:
        rows = conn.execute(
            "SELECT improvement_sqft FROM parcels "
            "WHERE county='Coconino' AND parcel_number='TEST-001'"
        ).fetchall()
    assert len(rows) == 1            # no duplicate
    assert rows[0]["improvement_sqft"] == 1600  # updated in place
