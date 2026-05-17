from src.config import scoring
from src.pipeline.score import score_candidate

CFG = scoring()
MARKET = {
    "name": "Forest Lakes",
    "demand_drivers": [
        {"name": "Black Canyon Lake", "lat": 34.402, "lon": -110.708,
         "weight": 1.0},
    ],
}


def test_component_maxes_sum_to_100():
    comps = CFG["components"]
    total = sum(c["max_points"] for c in comps.values())
    assert total == 100


def _parcel(**over):
    p = {
        "latitude": 34.402, "longitude": -110.708,
        "lot_acres": 1.0,
        "ownership_start_date": "2000-01-01",
        "owner_mailing_state": "CA",
        "owner_mailing_city": "LA",
        "situs_city": "Forest Lakes",
        "recent_refi": 0,
    }
    p.update(over)
    return p


def test_total_in_bounds_and_breakdown_present():
    s = score_candidate(_parcel(), MARKET,
                        [{"nightly_rate": 250, "occupancy": 0.6}], CFG)
    assert 0 <= s["total_score"] <= 100
    assert set(s["reasoning"]) == {"location", "lot", "comp_rent",
                                   "friability"}


def test_on_top_driver_earns_near_full_location():
    s = score_candidate(_parcel(), MARKET, [], CFG)
    assert s["location_score"] >= 39  # essentially on the driver


def test_far_parcel_loses_location():
    s = score_candidate(_parcel(latitude=33.0, longitude=-112.0),
                        MARKET, [], CFG)
    assert s["location_score"] == 0.0


def test_no_comps_zero_comp_rent():
    s = score_candidate(_parcel(), MARKET, [], CFG)
    assert s["comp_rent_score"] == 0.0
    assert s["comp_adr"] == 0.0


def test_strong_comps_raise_comp_rent():
    comps = [{"nightly_rate": 350, "occupancy": 0.7}] * 6
    s = score_candidate(_parcel(), MARKET, comps, CFG)
    assert s["comp_rent_score"] > 18  # near the 25 max


def test_long_tenure_out_of_state_high_friability():
    s = score_candidate(_parcel(), MARKET, [], CFG)
    assert s["friability_score"] >= 12  # of 15


def test_missing_coords_zero_location_not_crash():
    s = score_candidate(_parcel(latitude=None, longitude=None),
                        MARKET, [], CFG)
    assert s["location_score"] == 0.0
    assert 0 <= s["total_score"] <= 100
