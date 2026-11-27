"""Tests for the rule-based questions (brief, section 2 and section 12 scenario 5)."""
import pandas as pd

from src.dialogue import (MAX_QUESTIONS, apply_answer, available_tags, next_question,
                          rules_that_fire, sights_for_tags)

SIGHTS = pd.DataFrame({
    "sight_id": ["a", "b", "c"],
    "tags": ["culture;viewpoints", "nightlife", "culture"],
})


def default_state(**kw):
    s = {"sight_ids": [], "value_of_time": None, "mobility": None, "guests": 2,
         "room_type": None, "need_separate_bedrooms": None}
    s.update(kw)
    return s


def test_tags_only_offered_if_a_sight_has_them():
    assert available_tags(SIGHTS) == ["culture", "viewpoints", "nightlife"]


def test_sights_for_tags():
    assert sights_for_tags(SIGHTS, ["culture"]) == ["a", "c"]


def test_all_defaults_fire_r1_r2_r3_only():
    assert rules_that_fire(default_state()) == ["R1", "R2", "R3"]


def test_r4_fires_only_for_groups_of_3_or_more_without_room_type():
    assert "R4" in rules_that_fire(default_state(guests=3))
    assert "R4" not in rules_that_fire(default_state(guests=3, room_type="Entire home/apt"))
    assert "R4" not in rules_that_fire(default_state(guests=2))


def test_no_rule_fires_when_everything_is_set():
    s = default_state(sight_ids=["a"], value_of_time=5, mobility="walk_ok")
    assert next_question(s, 0, SIGHTS) is None


def test_scenario_5_max_three_questions_then_results():
    # Everything default and 4 guests: R1-R4 all fire, but only 3 are asked.
    state, asked = default_state(guests=4), []
    while (q := next_question(state, len(asked), SIGHTS)) is not None:
        asked.append(q.rule)
        state = apply_answer(state, q.rule, q.options[0][1], SIGHTS)
    assert asked == ["R1", "R2", "R3"]
    assert len(asked) == MAX_QUESTIONS


def test_each_answer_changes_one_parameter():
    s = default_state()
    assert apply_answer(s, "R1", "nightlife", SIGHTS)["sight_ids"] == ["b"]
    assert apply_answer(s, "R2", 20, SIGHTS)["value_of_time"] == 20.0
    assert apply_answer(s, "R3", "minimise_walking", SIGHTS)["mobility"] == "minimise_walking"
    assert apply_answer(s, "R4", True, SIGHTS)["need_separate_bedrooms"] is True
    # The original state is not modified.
    assert s == default_state()
