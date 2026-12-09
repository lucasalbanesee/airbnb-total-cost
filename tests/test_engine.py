"""Unit tests for the engine. Run from the project root:  python -m pytest -q

Most tests use small hand-made listings/sights so the expected numbers can be checked by hand.
"""
from itertools import permutations

import numpy as np
import pandas as pd
import pytest

from src.cost_model import trip_costs
from src.itinerary import assign_days, best_day_routes, best_middle_paths, spread_km
from src.recommend import (TripInputs, break_even_vs, candidate_set, closest_alternative, compare,
                           free_days, load_config, load_sights, recommend, verdict, vot_text)
from src.routing import RoutingParams, haversine_km, leg_fare, leg_hours, route_km

P = RoutingParams(detour_factor=1.3, walk_speed_kmh=4.0, transit_speed_kmh=15,
                  transit_wait_min=8, max_walk_km=1.5, fare_per_trip_eur=1.72)


# ------------------------------------------------------------------ routing
def test_haversine_one_degree_latitude():
    # One degree of latitude = 2*pi*R/360 = 111.195 km with R = 6371.
    assert haversine_km(38.0, -9.0, 39.0, -9.0) == pytest.approx(111.195, abs=0.01)


def test_haversine_zero_and_symmetric():
    assert haversine_km(38.7, -9.1, 38.7, -9.1) == 0
    assert haversine_km(38.7, -9.1, 38.8, -9.2) == pytest.approx(haversine_km(38.8, -9.2, 38.7, -9.1))


def test_detour_applied_once():
    assert route_km(38.0, -9.0, 39.0, -9.0, P) == pytest.approx(111.195 * 1.3, abs=0.01)


def test_walk_leg():
    # 1.0 km <= 1.5 km -> walk: 1.0 / 4.0 = 0.25 h, no fare
    assert leg_hours(1.0, P) == pytest.approx(0.25)
    assert leg_fare(1.0, P) == 0


def test_threshold_is_inclusive():
    assert leg_fare(1.5, P) == 0          # exactly max_walk_km is still walked
    assert leg_fare(1.5001, P) == 1.72


def test_transit_leg():
    # 3.0 km -> transit: 3/15 + 8/60 = 0.2 + 0.1333 h, fare 1.72
    assert leg_hours(3.0, P) == pytest.approx(0.2 + 8 / 60)
    assert leg_fare(3.0, P) == 1.72


# ------------------------------------------------------------------ itinerary
def _sights(points):
    return pd.DataFrame({"sight_id": [f"s{i}" for i in range(len(points))],
                         "name": [f"S{i}" for i in range(len(points))],
                         "lat": [a for a, _ in points], "lon": [b for _, b in points],
                         "visit_minutes": 30})


def test_days_respect_nights_and_max_per_day():
    rng = np.random.default_rng(0)
    pts = list(zip(38.70 + rng.random(12) * 0.08, -9.20 + rng.random(12) * 0.1))
    days = assign_days(_sights(pts), nights=2, max_per_day=6)
    assert len(days) == 2
    assert sorted(len(d) for d in days) == [6, 6]
    assert sum(len(d) for d in days) == 12


def test_too_many_sights_raises():
    pts = [(38.7 + i * 0.001, -9.1) for i in range(7)]
    with pytest.raises(ValueError):
        assign_days(_sights(pts), nights=1, max_per_day=6)


def test_fewer_sights_than_nights_uses_one_day_if_they_fit():
    # 2 sights fit in one day (max 6), so 4 nights do not create 2 half-empty days.
    days = assign_days(_sights([(38.70, -9.14), (38.69, -9.21)]), nights=4)
    assert len(days) == 1


def test_seven_sights_in_two_areas_give_two_days_by_area():
    # 4 sights around Belem, 3 in the centre, 4 nights -> ceil(7/6) = 2 days, one per area
    # (the old rule made 4 days and split Belem over 3 of them).
    belem = [(38.6978, -9.2056), (38.6916, -9.2159), (38.6936, -9.2057), (38.6959, -9.1936)]
    centre = [(38.7077, -9.1365), (38.7139, -9.1335), (38.7098, -9.1328)]
    days = assign_days(_sights(belem + centre), nights=4)
    assert len(days) == 2
    assert sorted(len(d) for d in days) == [3, 4]
    assert days[0]["lon"].max() < -9.19   # west day = Belem only
    assert days[1]["lon"].min() > -9.14   # east day = centre only


BELEM_1 = [(38.6936, -9.2057)]                          # Padrao
CENTRE_7 = [(38.7072, -9.1431), (38.7134, -9.1456), (38.7139, -9.1335), (38.7117, -9.1301),
            (38.7191, -9.1329), (38.7155, -9.1440), (38.7121, -9.1394)]


def test_far_sights_get_separate_days_when_nights_allow():
    far = _sights([(38.70, -9.14), (38.69, -9.21)])     # ~6 km apart
    assert len(assign_days(far, nights=4, max_radius_km=2.0)) == 2
    near = _sights([(38.7077, -9.1365), (38.7098, -9.1328)])  # ~0.4 km apart
    assert len(assign_days(near, nights=4, max_radius_km=2.0)) == 1


def test_overfull_area_is_split_not_mixed_with_another_area():
    # 1 sight in Belem + 7 in the centre, 3 nights. The old rule made 2 days and pushed a
    # centre sight onto the Belem day. Now the centre is split in two and Belem stays alone.
    sights = _sights(BELEM_1 + CENTRE_7)
    days = assign_days(sights, nights=3, max_per_day=6, max_radius_km=2.0)
    assert len(days) == 3
    assert all(spread_km(d) <= 2.0 for d in days)
    assert len(days[0]) == 1 and days[0]["lon"].iloc[0] < -9.2   # Belem alone, westmost


def test_never_more_days_than_nights():
    sights = _sights(BELEM_1 + CENTRE_7[:3])
    days = assign_days(sights, nights=1, max_radius_km=2.0)
    assert len(days) == 1  # cannot separate the areas with one night: one mixed day


def _brute_force_day_hours(lat, lon, day):
    """Reference: try every order for one listing, no tricks."""
    pts = list(zip(day["lat"], day["lon"]))
    best = np.inf
    for perm in permutations(range(len(pts))):
        route = [(lat, lon)] + [pts[i] for i in perm] + [(lat, lon)]
        h = sum(float(leg_hours(route_km(*a, *b, P), P)) for a, b in zip(route[:-1], route[1:]))
        best = min(best, h)
    return best


def test_fast_route_equals_brute_force():
    day = _sights([(38.7139, -9.1335), (38.7098, -9.1328), (38.7117, -9.1301),
                   (38.7078, -9.1365), (38.6977, -9.2056)])
    listings_lat = np.array([38.7200, 38.7000, 38.7500])
    listings_lon = np.array([-9.1400, -9.1900, -9.1500])
    middle = best_middle_paths(day, P)
    fast = best_day_routes(listings_lat, listings_lon, day, middle, P)["hours"]
    for i in range(3):
        assert fast[i] == pytest.approx(_brute_force_day_hours(listings_lat[i], listings_lon[i], day))


def test_single_sight_day_is_round_trip():
    day = _sights([(38.71, -9.14)])
    middle = best_middle_paths(day, P)
    r = best_day_routes([38.72], [-9.14], day, middle, P)
    one_way = float(leg_hours(route_km(38.72, -9.14, 38.71, -9.14, P), P))
    assert r["hours"][0] == pytest.approx(2 * one_way)


# ------------------------------------------------------------------ cost model
def _listings(rows, minimum_nights=1):
    df = pd.DataFrame(rows, columns=["id", "latitude", "longitude", "price", "accommodates",
                                     "room_type", "bedrooms"])
    df["minimum_nights"] = minimum_nights
    df["maximum_nights"] = 365
    return df


def test_cost_formula_by_hand():
    # Listing 1 km (straight) north of a single sight -> 1.3 km route -> walked both ways.
    sight_lat, sight_lon = 38.70, -9.14
    dlat = 1.0 / 111.195
    L = _listings([(1, sight_lat + dlat, sight_lon, 100.0, 2, "Entire home/apt", 1)])
    days = [_sights([(sight_lat, sight_lon)])]
    out = trip_costs(L, days, nights=3, guests=2, value_of_time=10, p=P).iloc[0]
    hours = 2 * 1.3 / 4.0                                   # two walked legs of 1.3 km
    assert out["stay_cost"] == 300
    assert out["transit_legs"] == 0
    assert out["transport_cost"] == 0
    assert out["travel_hours"] == pytest.approx(hours, rel=1e-4)
    assert out["time_cost"] == pytest.approx(hours * 10 * 2, rel=1e-4)
    assert out["total_cost"] == pytest.approx(300 + hours * 20, rel=1e-4)
    assert out["cash_cost"] == 300


def test_transport_cost_scales_with_guests():
    L = _listings([(1, 38.75, -9.14, 100.0, 4, "Entire home/apt", 2)])   # far from the sight
    days = [_sights([(38.70, -9.14)])]
    one = trip_costs(L, days, 2, 1, 0, P).iloc[0]
    four = trip_costs(L, days, 2, 4, 0, P).iloc[0]
    assert one["transit_legs"] == 2
    assert one["transport_cost"] == pytest.approx(2 * 1.72)
    assert four["transport_cost"] == pytest.approx(4 * one["transport_cost"])


def test_vot_zero_best_never_costs_more_cash():
    """Acceptance criterion (brief, section 11): with value of time 0, total == cash, so the
    best-total listing never costs more cash than the cheapest-nightly one. If its stay is
    pricier, it must be because its transport cost is lower."""
    rng = np.random.default_rng(1)
    n = 300
    L = _listings([(i, 38.69 + rng.random() * 0.08, -9.22 + rng.random() * 0.12,
                    float(rng.integers(40, 300)), 2, "Entire home/apt", 1) for i in range(n)])
    days = [_sights([(38.7139, -9.1335), (38.7098, -9.1328)]), _sights([(38.6977, -9.2056)])]
    out = trip_costs(L, days, nights=3, guests=2, value_of_time=0, p=P)
    assert np.allclose(out["total_cost"], out["cash_cost"])
    best = out.sort_values(["total_cost", "id"]).iloc[0]
    cheapest = out.sort_values(["price", "total_cost", "id"]).iloc[0]
    assert best["cash_cost"] <= cheapest["cash_cost"] + 1e-9
    if best["stay_cost"] > cheapest["stay_cost"]:
        assert best["transport_cost"] < cheapest["transport_cost"]


# ------------------------------------------------------------------ recommend
def test_candidate_set_budget_and_guests():
    L = _listings([(1, 38.7, -9.1, 100.0, 2, "Entire home/apt", 1),   # 400: inside budget
                   (2, 38.7, -9.1, 110.0, 2, "Entire home/apt", 1),   # 440: inside premium window
                   (3, 38.7, -9.1, 111.0, 2, "Entire home/apt", 1),   # 444: over budget + window
                   (4, 38.7, -9.1, 50.0, 1, "Private room", 1)])      # too small
    inp = TripInputs(stay_budget_eur=400, nights=4, guests=2, premium_window_eur=40, sight_ids=["x"])
    c = candidate_set(L, inp)
    assert list(c["id"]) == [1, 2]
    assert list(c["over_budget"]) == [False, True]


def test_minimum_nights_must_fit_the_trip():
    L = _listings([(1, 38.7, -9.1, 50.0, 2, "Entire home/apt", 1),
                   (2, 38.7, -9.1, 50.0, 2, "Entire home/apt", 1),
                   (3, 38.7, -9.1, 50.0, 2, "Entire home/apt", 1)])
    L["minimum_nights"] = [1, 4, 5]   # 4-night trip: a 4-night minimum is fine, 5 is not
    inp = TripInputs(stay_budget_eur=400, nights=4, guests=2, sight_ids=["x"])
    assert list(candidate_set(L, inp)["id"]) == [1, 2]


def test_maximum_nights_must_fit_the_trip():
    L = _listings([(1, 38.7, -9.1, 50.0, 2, "Entire home/apt", 1),
                   (2, 38.7, -9.1, 50.0, 2, "Entire home/apt", 1),
                   (3, 38.7, -9.1, 50.0, 2, "Entire home/apt", 1)])
    L["maximum_nights"] = [3, 4, 30]   # 4-night trip: a 3-night maximum is too short
    inp = TripInputs(stay_budget_eur=400, nights=4, guests=2, sight_ids=["x"])
    assert list(candidate_set(L, inp)["id"]) == [2, 3]


def test_groups_above_room_limit_get_entire_homes_only():
    # A private room "for 4" may be priced per room, so 3+ guests only see entire homes.
    L = _listings([(1, 38.7, -9.1, 40.0, 4, "Private room", 2),
                   (2, 38.7, -9.1, 60.0, 4, "Hotel room", 1),
                   (3, 38.7, -9.1, 90.0, 4, "Entire home/apt", 2)])
    big = TripInputs(stay_budget_eur=1000, guests=3, sight_ids=["x"])
    couple = TripInputs(stay_budget_eur=1000, guests=2, sight_ids=["x"])
    assert list(candidate_set(L, big, rooms_max_guests=2)["id"]) == [3]
    assert list(candidate_set(L, couple, rooms_max_guests=2)["id"]) == [1, 2, 3]


def test_separate_bedrooms_filter():
    L = _listings([(1, 38.7, -9.1, 100.0, 4, "Entire home/apt", 1),
                   (2, 38.7, -9.1, 100.0, 4, "Entire home/apt", 2),
                   (3, 38.7, -9.1, 100.0, 4, "Private room", 2)])
    inp = TripInputs(stay_budget_eur=1000, guests=4, sight_ids=["x"], need_separate_bedrooms=True)
    assert list(candidate_set(L, inp)["id"]) == [2]


def _row(**kw):
    base = dict(id=1, price=50, stay_cost=200, transport_cost=20, time_cost=100,
                total_cost=320, cash_cost=220, travel_hours=5, transit_legs=6)
    base.update(kw)
    return pd.Series(base)


def test_verdict_cheaper_wins_when_same_listing():
    r = _row()
    assert verdict(r, r, 10)["winner"] == "cheaper"
    assert "Your cheapest option is also your best total trip cost" in verdict(r, r, 10)["text"]


def test_verdict_pricier_mentions_cash_honestly():
    cheap = _row()
    best = _row(id=2, price=60, stay_cost=240, transport_cost=5, time_cost=30,
                total_cost=275, cash_cost=245, travel_hours=1.5, transit_legs=2)
    v = verdict(cheap, best, 10)
    assert v["winner"] == "pricier"
    assert "Total saving: EUR 45.00" in v["text"]
    assert "In cash alone you pay EUR 25.00 more" in v["text"]
    assert "stay EUR 40.00 more" in v["text"]
    assert "travel time 3.5 hours less" in v["text"]
    assert compare(cheap, best)["stay_cost"] == 40


def test_too_many_sights_for_the_nights_returns_a_message_not_a_crash():
    # Found by src/stress_test.py: 1 night with 12 sights raised an uncaught ValueError.
    cfg = load_config()
    sights = load_sights(cfg)["sight_id"].tolist()[:12]
    res = recommend(TripInputs(stay_budget_eur=600, nights=1, guests=2, sight_ids=sights), cfg)
    assert not res["ok"]
    assert "12 sights do not fit in 1 night(s)" in res["message"]
    assert "at most 6 sights" in res["message"]
    # Exactly at the limit (6 a night) still works.
    res = recommend(TripInputs(stay_budget_eur=600, nights=2, guests=2, sight_ids=sights), cfg)
    assert res["ok"]


def test_end_to_end_real_data_runs():
    cfg = load_config()
    inp = TripInputs(stay_budget_eur=600, nights=4, guests=2,
                     sight_ids=["castelo_sao_jorge", "se_lisboa", "torre_belem", "mosteiro_jeronimos"],
                     value_of_time_eur_per_hour=10, mobility="walk_ok")
    res = recommend(inp, cfg)
    assert res["ok"]
    assert res["n_candidates"] > 0
    assert res["ranked"]["total_cost"].is_monotonic_increasing
    assert len(res["plan"]) >= 1


# ------------------------------------------------------------------ free days (added 2026-12-04)
def test_stay_has_one_day_per_night_with_free_days_to_the_centre():
    # 4 central sights fit in 1 sightseeing day; a 4-night stay must still count 4 days out.
    cfg = load_config()
    inp = TripInputs(stay_budget_eur=2500, nights=4, guests=2, value_of_time_eur_per_hour=25,
                     sight_ids=["castelo_sao_jorge", "se_lisboa", "praca_comercio", "miradouro_santa_luzia"],
                     mobility="walk_ok")
    res = recommend(inp, cfg)
    names = [list(d["name"]) for d in res["days"]]
    assert len(res["days"]) == 4
    assert sum(n == ["Free day: into the city centre"] for n in names) == 3


def test_longer_stay_makes_location_matter_more():
    # Two listings, one next to the centre and one far away, one sight in the centre.
    # The far listing's travel-hours gap must GROW with the number of nights (it used to stay flat).
    centre = _sights([(38.7077, -9.1365)]).assign(sight_id="praca_comercio")
    cfg = {"itinerary": {"free_day_trips": True, "free_day_destination": "praca_comercio"}}
    L = _listings([(1, 38.7080, -9.1370, 50.0, 2, "Entire home/apt", 1),   # central
                   (2, 38.7600, -9.1900, 40.0, 2, "Entire home/apt", 1)])  # ~7 km out

    def gap(nights):
        days = [centre] + free_days(centre, nights - 1, cfg)
        out = trip_costs(L, days, nights, 2, 20, P).set_index("id")
        return out.loc[2, "travel_hours"] - out.loc[1, "travel_hours"]

    assert gap(4) > gap(2) > gap(1) > 0


def test_free_days_can_be_switched_off():
    centre = _sights([(38.7077, -9.1365)]).assign(sight_id="praca_comercio")
    off = {"itinerary": {"free_day_trips": False, "free_day_destination": "praca_comercio"}}
    assert free_days(centre, 3, off) == []


# ------------------------------------------------------------------ cheapest = best (added 2026-12-09)
def _example_with_vot(v):
    # The case Lucas found in the app: 3 nights, 1 guest, EUR 750, Culture + Viewpoints, walking fine.
    from src.dialogue import sights_for_tags
    cfg = load_config()
    sights = load_sights(cfg)
    inp = TripInputs(stay_budget_eur=750, nights=3, guests=1, premium_window_eur=40,
                     sight_ids=sights_for_tags(sights, ["culture", "viewpoints"]),
                     value_of_time_eur_per_hour=v, mobility="walk_ok")
    return recommend(inp, cfg)


def test_cheapest_is_best_gets_closest_alternative_and_exact_break_even():
    res = _example_with_vot(14.0)
    assert res["cheapest_is_best"]
    best, alt = res["best"], res["alternative"]
    assert best["price"] == 23.4 and alt["price"] == 30.0
    assert alt["price"] > best["price"]
    # The alternative is the lowest total among pricier listings.
    pricier = res["ranked"][res["ranked"]["price"] > best["price"]]
    assert alt["id"] == pricier.sort_values(["total_cost", "id"]).iloc[0]["id"]
    assert res["alternative_comparison"]["total_cost"] > 0  # it loses at EUR 14/h
    be = res["break_even"]
    assert be["status"] == "ok"
    assert round(be["value_of_time"], 2) == 22.25
    # The break-even is real: just below it the cheapest still wins, just above a pricier stay wins.
    assert _example_with_vot(22.24)["cheapest_is_best"]
    above = _example_with_vot(22.26)
    assert not above["cheapest_is_best"] and above["best"]["price"] > above["cheapest"]["price"]
    assert "Your cheapest option is also your best" in res["verdict"]["text"]


def test_different_listings_keep_the_two_listing_comparison():
    res = _example_with_vot(30.0)
    assert not res["cheapest_is_best"]
    assert res["alternative"] is None and res["break_even"] is None
    assert "better-located listing wins" in res["verdict"]["text"]


def test_same_price_tie_is_not_called_better_located():
    cheap = _row(id=1, price=50, stay_cost=200, total_cost=300, cash_cost=230, transport_cost=30,
                 time_cost=70, travel_hours=3.5, transit_legs=9)
    other = _row(id=2, price=50, stay_cost=200, total_cost=290, cash_cost=220, transport_cost=20,
                 time_cost=70, travel_hours=3.5, transit_legs=6)
    text = verdict(cheap, other, 10)["text"]
    assert text.startswith("Another listing at the same nightly price wins")
    assert "better-located" not in text


def test_break_even_edge_cases():
    c = _row(id=1, price=50, cash_cost=200, travel_hours=3.0)
    slower = _row(id=2, price=60, cash_cost=240, travel_hours=4.0)
    faster = _row(id=3, price=60, cash_cost=240, travel_hours=2.0)
    assert break_even_vs(pd.DataFrame([c]), c, 2) == {"status": "no_pricier"}
    assert break_even_vs(pd.DataFrame([c, slower]), c, 2) == {"status": "none_faster"}
    # (240 - 200) / ((3 - 2) * 2 guests) = EUR 20/h
    assert break_even_vs(pd.DataFrame([c, slower, faster]), c, 2) == {"status": "ok", "value_of_time": 20.0}
    assert closest_alternative(pd.DataFrame([c]), c) is None


def test_value_of_time_is_shown_as_typed():
    assert vot_text(20.0) == "20" and vot_text(22.3) == "22.3" and vot_text(7.25) == "7.25"
