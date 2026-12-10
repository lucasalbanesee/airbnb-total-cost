"""End-to-end test of the Streamlit app (app.py) with Streamlit's AppTest: no browser needed.

It fills in the form like a user, answers the follow-up questions and checks what the results
page says. If this passes, the demo flow works.
"""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")  # AppTest resolves paths from tests/
TIMEOUT = 180  # the first run loads 13k listings and computes every candidate


def start():
    at = AppTest.from_file(APP, default_timeout=TIMEOUT).run()
    assert not at.exception
    return at


def by_label(widgets, text):
    return next(w for w in widgets if w.label.startswith(text))


def page_text(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    parts += [e.value for e in at.success] + [e.value for e in at.info] + [e.value for e in at.warning]
    return "\n".join(str(p) for p in parts)


def test_budget_is_required():
    at = start()
    by_label(at.button, "Find my best stay").click().run()
    assert any("stay budget" in e.value for e in at.error)


def test_questions_then_results_scenario_5():
    # Brief scenario 5: only a budget -> R1, R2, R3 are asked (max 3), then results.
    at = start()
    by_label(at.number_input, "Stay budget").set_value(600)
    by_label(at.button, "Find my best stay").click().run()
    asked = []
    for answer in ["Culture", "€10", "Walking is fine"]:
        asked.append(at.subheader[0].value)
        by_label(at.button, answer).click().run()
        assert not at.exception
    assert asked == ["Quick question 1", "Quick question 2", "Quick question 3"]
    text = page_text(at)
    assert "listings fit your group and budget" in text
    assert "You answered" in text
    # One map (2026-12-10), coloured by total trip cost first; the switch changes it without errors.
    colour = by_label(at.radio, "Colour the listings by")
    assert colour.value == "total_cost"
    colour.set_value("price").run()
    assert not at.exception


@pytest.mark.parametrize("persona", ["A", "B"])
def test_worked_examples_match_the_app(persona):
    # The two worked examples in outputs/worked_examples.md, entered through the UI.
    at = start()
    # Same couple; only the value of time differs (A: EUR 20/h, B: the default EUR 10/h).
    nights, guests, budget, tags = 4, 2, 600, ["culture", "viewpoints"]
    vot = {"A": 20.0, "B": 10.0}[persona]
    by_label(at.number_input, "Nights").set_value(nights)
    by_label(at.number_input, "Guests").set_value(guests)
    by_label(at.number_input, "Stay budget").set_value(budget)
    by_label(at.number_input, "Value of your time").set_value(vot)
    by_label(at.multiselect, "Interests").set_value(tags)
    by_label(at.radio, "Walking").set_value("walk_ok")
    by_label(at.button, "Find my best stay").click().run()
    if guests >= 3:  # rule R4: separate bedrooms?
        by_label(at.button, "No").click().run()
    assert not at.exception
    text = page_text(at)
    assert "6,806 listings fit" in text
    if persona == "A":
        assert any("better-located listing wins" in s.value and "EUR 28.45" in s.value for s in at.success)
    else:
        assert any("Your cheapest option is also your best" in i.value for i in at.info)
        # Never compares a listing with itself: the closest alternative is shown instead.
        assert any("closest alternative" in h.value for h in at.subheader)


def test_too_many_sights_shows_a_message_not_a_crash():
    # Found by src/stress_test.py: 1 night + "Culture" (7 sights, max 6 a day) crashed the app.
    at = start()
    by_label(at.number_input, "Nights").set_value(1)
    by_label(at.number_input, "Stay budget").set_value(300)
    by_label(at.button, "Find my best stay").click().run()
    for answer in ["Culture", "€10", "Walking is fine"]:
        by_label(at.button, answer).click().run()
        assert not at.exception
    assert any("do not fit in 1 night(s)" in e.value for e in at.error)
