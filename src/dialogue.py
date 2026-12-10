"""Rule-based follow-up questions (brief, section 2, rules R1-R4). No LLM.

Each question fires only when its rule is true, and each answer changes exactly one input.
The app asks at most MAX_QUESTIONS, in the order R1, R2, R3, R4.

The form state the rules look at is a plain dict, so this file can be tested without Streamlit:
    sight_ids            list[str]      chosen sights (empty = none chosen)
    value_of_time        float | None   None = the user left it at the default
    mobility             str | None     None = not set
    guests               int
    room_type            str | None     None = any
    need_separate_bedrooms  bool | None None = not asked
"""
import re
from dataclasses import dataclass

import pandas as pd

MAX_QUESTIONS = 3

# Display names for the tags used in data/sights.csv. A tag is only offered if at least one
# sight has it (food_markets currently has none, so it is not offered).
TAG_LABELS = {
    "culture": "Culture",
    "viewpoints": "Viewpoints",
    "nightlife": "Nightlife",
    "beaches_river": "Beaches / river",
    "food_markets": "Food markets",
}

# R2 answer options from the brief: EUR per person for 1 hour saved per day = EUR/hour.
VALUE_OF_TIME_OPTIONS = [0, 5, 10, 20]


@dataclass
class Question:
    rule: str                        # "R1".."R4"
    text: str
    options: list[tuple[str, object]]  # (button label, value passed to apply_answer)


def available_tags(sights: pd.DataFrame) -> list[str]:
    """Tags that at least one sight has, in TAG_LABELS order."""
    present = {t for tags in sights["tags"] for t in str(tags).split(";")}
    return [t for t in TAG_LABELS if t in present]


def sights_for_tags(sights: pd.DataFrame, tags: list[str]) -> list[str]:
    """All sight_ids that have at least one of the tags."""
    wanted = set(tags)
    mask = sights["tags"].map(lambda s: bool(wanted & set(str(s).split(";"))))
    return sights.loc[mask, "sight_id"].tolist()


def rules_that_fire(state: dict) -> list[str]:
    fired = []
    if not state["sight_ids"]:
        fired.append("R1")
    if state["value_of_time"] is None:
        fired.append("R2")
    if state["mobility"] is None:
        fired.append("R3")
    if state["guests"] >= 3 and state["room_type"] is None and state["need_separate_bedrooms"] is None:
        fired.append("R4")
    return fired


def build_question(rule: str, sights: pd.DataFrame) -> Question:
    if rule == "R1":
        return Question("R1", "What do you want to do most?",
                        [(TAG_LABELS[t], t) for t in available_tags(sights)])
    if rule == "R2":
        return Question("R2", "If a better location saved you 1 hour of travel per day, "
                              "how much would you pay for that per person?",
                        [(f"€{v}", v) for v in VALUE_OF_TIME_OPTIONS])
    if rule == "R3":
        return Question("R3", "Are steep streets and long walks fine, or do you prefer to minimise walking?",
                        [("Walking is fine", "walk_ok"), ("Minimise walking", "minimise_walking")])
    if rule == "R4":
        return Question("R4", "Do you need separate bedrooms?", [("Yes", True), ("No", False)])
    raise ValueError(f"unknown rule {rule}")


def next_question(state: dict, n_asked: int, sights: pd.DataFrame) -> Question | None:
    """The next question to ask, or None when no rule fires or the limit is reached."""
    if n_asked >= MAX_QUESTIONS:
        return None
    fired = rules_that_fire(state)
    return build_question(fired[0], sights) if fired else None


# ---------------------------------------------------------------- free-text answers
# Words that point to an option, used when there is no LLM (or it fails). Deliberately simple:
# if nothing matches, the app asks the user to click a button instead of guessing.
KEYWORDS = {
    "R1": {"culture": ["culture", "museum", "history", "historic", "monument", "church", "castle", "art"],
           "viewpoints": ["view", "miradouro", "panorama", "sunset", "lookout"],
           "nightlife": ["night", "bar", "party", "club", "drink", "fado"],
           "beaches_river": ["beach", "river", "water", "sea", "riverside", "tejo", "tagus"],
           "food_markets": ["food", "market", "eat"]},
    "R3": {"minimise_walking": ["minimi", "less walk", "not walk", "don't walk", "dont walk", "avoid",
                                "knee", "tired", "stroller", "pram", "wheelchair", "elderly", "hate"],
           "walk_ok": ["fine", "ok", "okay", "love", "like walk", "happy", "no problem", "sure"]},
    # "No" words first: "not needed" contains "need".
    "R4": {False: ["no", "nope", "not", "don't", "dont", "share", "sharing"],
           True: ["yes", "yeah", "need", "separate", "please"]},
}
WORD_START = r"\b"  # regex: start of a word
NO_WORDS = ["nothing", "zero", "none", "free", "don't care", "dont care"]


def rule_based_parse(q: "Question", text: str):
    """Map free text to one of q.options' values, or None if unclear."""
    t = text.lower()
    allowed = [v for _, v in q.options]
    if q.rule == "R2":
        # Snap the first number to the nearest allowed option ("15 euros" -> 10 or 20: nearest, lower on ties).
        m = re.search(r"\d+(?:[.,]\d+)?", t)
        if m:
            x = float(m.group().replace(",", "."))
            return min(allowed, key=lambda v: (abs(v - x), v))
        return 0 if any(w in t for w in NO_WORDS) else None
    # The first keyword list checked wins, so "minimise" beats "fine" and "no" beats "need".
    for value, words in KEYWORDS[q.rule].items():
        # Match at the start of a word, so "ok" does not match inside "book".
        if value in allowed and any(re.search(WORD_START + re.escape(w), t) for w in words):
            return value
    return None


def parse_free_text(q: "Question", text: str, cfg: dict, client=None):
    """Free-text answer -> option value. The LLM first (if its key is set), then keywords.
    Returns (value or None, how) where how is 'llm', 'rules' or 'unclear'."""
    from src.explain import ask_llm_json, llm_available  # local import: avoids a cycle

    labels = [label for label, _ in q.options]
    if client is not None or llm_available(cfg):
        schema = {"type": "object", "properties": {"choice": {"type": "string", "enum": labels + ["unclear"]}},
                  "required": ["choice"], "additionalProperties": False}
        system = ("Map the traveller's answer to exactly one of the allowed options. "
                  "Answer 'unclear' if it does not clearly match one.")
        user = f"Question: {q.text}\nAllowed options: {labels}\nTraveller's answer: {text}"
        try:
            choice = ask_llm_json(system, user, schema, cfg, client)["choice"]
            if choice in labels:
                return dict(q.options)[choice], "llm"
        except Exception:
            pass  # fall through to the keyword rules
    value = rule_based_parse(q, text)
    return value, ("rules" if value is not None else "unclear")


def apply_answer(state: dict, rule: str, value, sights: pd.DataFrame) -> dict:
    """Return a new state with the answer applied. Each answer sets exactly one input."""
    new = dict(state)
    if rule == "R1":
        new["sight_ids"] = sights_for_tags(sights, [value])
    elif rule == "R2":
        new["value_of_time"] = float(value)
    elif rule == "R3":
        new["mobility"] = value
    elif rule == "R4":
        new["need_separate_bedrooms"] = bool(value)
    else:
        raise ValueError(f"unknown rule {rule}")
    return new
