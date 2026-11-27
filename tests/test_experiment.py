"""Tests for the persona sweep (src/experiment.py)."""
import pytest

from src.experiment import PERSONAS, best_and_cheapest, persona_inputs, run_persona
from src.recommend import load_config, load_listings, load_sights, recommend

CFG = load_config()
LISTINGS, SIGHTS = load_listings(CFG), load_sights(CFG)
FRIENDS = next(p for p in PERSONAS if p.key == "friends")


@pytest.fixture(scope="module")
def friends_vot0():
    return recommend(persona_inputs(FRIENDS, SIGHTS, 0), CFG, LISTINGS, SIGHTS)


@pytest.mark.parametrize("vot", [0, 7.5, 10, 25])
def test_shortcut_matches_full_engine(friends_vot0, vot):
    # The sweep re-uses the value-of-time-0 run; it must pick the same listings as a full run.
    b, c = best_and_cheapest(friends_vot0["ranked"], FRIENDS.guests, vot)
    full = recommend(persona_inputs(FRIENDS, SIGHTS, vot), CFG, LISTINGS, SIGHTS)
    assert friends_vot0["ranked"].iloc[b]["id"] == full["best"]["id"]
    assert friends_vot0["ranked"].iloc[c]["id"] == full["cheapest"]["id"]


def test_break_even_is_where_pricier_starts_winning():
    summary, _, fine = run_persona(FRIENDS, CFG, LISTINGS, SIGHTS)
    be = summary["break_even_vot_eur_per_hour"]
    assert be is not None
    before = fine[fine["value_of_time_eur_per_hour"] < be - 1e-9]
    at = fine[abs(fine["value_of_time_eur_per_hour"] - be) < 1e-9].iloc[0]
    assert not before["best_is_pricier"].any()
    assert at["best_is_pricier"] and at["total_saving_eur"] >= 0


def test_value_of_time_zero_never_picks_a_pricier_stay():
    # With time worth nothing, a pricier stay can only win through lower transport cost.
    for p in PERSONAS:
        summary, _, fine = run_persona(p, CFG, LISTINGS, SIGHTS)
        row = fine.iloc[0]
        assert row["value_of_time_eur_per_hour"] == 0
        assert row["extra_cash_eur"] <= 1e-9
