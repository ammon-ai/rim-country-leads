from datetime import date, timedelta

from src.config import filters
from src.pipeline.filter import (
    _entity_problem, _norm_addr, _years_owned, evaluate,
)

F = filters()
MARKET_SFR = {"county": "Coconino", "cabin_market": False}
MARKET_CABIN = {"county": "Coconino", "cabin_market": True}


def _good_parcel(**over):
    p = {
        "property_type": "single_family",
        "property_type_raw": "Single Family Residence",
        "improvement_sqft": 1800,
        "bedrooms": 3,
        "situs_address": "123 Pine Trail",
        "situs_city": "Forest Lakes",
        "owner_mailing_address": "9 Beacon St",
        "owner_mailing_state": "MA",
        "owner_mailing_city": "Boston",
        "ownership_start_date": "2008-04-01",
        "owner_name": "JOHN A SMITH",
        "latitude": 34.46,
        "longitude": -110.95,
    }
    p.update(over)
    return p


def test_clean_parcel_passes():
    assert evaluate(_good_parcel(), MARKET_SFR, F, set(), []) == []


def test_small_sqft_fails_sfr_but_cabin_floor_lower():
    p = _good_parcel(improvement_sqft=1000)
    assert any(r.startswith("sqft") for r in
               evaluate(p, MARKET_SFR, F, set(), []))
    # 1000 sqft clears the 800 cabin floor
    assert not any(r.startswith("sqft") for r in
                   evaluate(p, MARKET_CABIN, F, set(), []))


def test_owner_occupied_in_state_fails():
    p = _good_parcel(owner_mailing_address="123 Pine Trail",
                      owner_mailing_state="AZ", owner_mailing_city="Forest Lakes")
    assert "owner_occupied" in evaluate(p, MARKET_SFR, F, set(), [])


def test_out_of_state_owner_occupied_still_qualifies():
    # same mailing/situs string but out of state -> still absentee-qualifying
    p = _good_parcel(owner_mailing_address="123 Pine Trail",
                      owner_mailing_state="CA")
    assert "owner_occupied" not in evaluate(p, MARKET_SFR, F, set(), [])


def test_short_tenure_fails():
    recent = (date.today() - timedelta(days=365 * 3)).isoformat()
    p = _good_parcel(ownership_start_date=recent)
    assert any(r.startswith("tenure") for r in
               evaluate(p, MARKET_SFR, F, set(), []))


def test_currently_listed_excluded():
    listed = {_norm_addr("123 Pine Trail")}
    assert "currently_listed" in evaluate(_good_parcel(), MARKET_SFR, F,
                                          listed, [])


def test_active_str_within_radius_excluded():
    pts = [(34.4601, -110.9501)]  # ~30 ft away
    assert "active_str" in evaluate(_good_parcel(), MARKET_SFR, F, set(), pts)


def test_messy_trust_excluded_single_grantor_ok():
    assert _entity_problem("SMITH FAMILY TRUST", F) is None
    assert _entity_problem("SMITH TRUST, JANE & JOHN CO-TRUSTEES", F) \
        == "messy_trust"
    assert _entity_problem("WELLS FARGO BANK NA", F).startswith(
        "excluded_entity")


def test_llc_is_fine():
    assert "owner" not in str(
        evaluate(_good_parcel(owner_name="RIM HOLDINGS LLC"),
                 MARKET_SFR, F, set(), []))


def test_years_owned_parses_formats():
    assert _years_owned("2000-01-01") > 24
    assert _years_owned("01/01/2000") > 24
    assert _years_owned(None) is None
    # epoch millis for 2010-01-01
    assert 14 < _years_owned("1262304000000") < 17
