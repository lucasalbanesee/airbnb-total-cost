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


@pytest.mark.parametrize("persona", ["A", "B"])
def test_worked_examples_match_the_app(persona):
    # The two worked examples in outputs/worked_examples.md, entered through the UI.
    at = start()
    nights, guests, budget, tags = {"A": (3, 4, 750, ["nightlife", "viewpoints"]),
                                    "B": (4, 2, 600, ["culture", "viewpoints"])}[persona]
    by_label(at.number_input, "Nights").set_value(nights)
    by_label(at.number_input, "Guests").set_value(guests)
    by_label(at.number_input, "Stay budget").set_value(budget)
    by_label(at.number_input, "Value of your time").set_value(10.0)
    by_label(at.multiselect, "Interests").set_value(tags)
    by_label(at.radio, "Walking").set_value("walk_ok")
    by_label(at.button, "Find my best stay").click().run()
    if guests >= 3:  # rule R4: separate bedrooms?
        by_label(at.button, "No").click().run()
    assert not at.exception
    text = page_text(at)
    if persona == "A":
        assert "4,679 listings fit" in text
        assert any("better-located listing wins" in s.value and "EUR 22.39" in s.value for s in at.success)
    else:
        assert "6,806 listings fit" in text
        assert any("Stay with the cheaper listing" in i.value for i in at.info)
