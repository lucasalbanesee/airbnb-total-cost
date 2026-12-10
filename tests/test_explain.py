"""Tests for the LLM layer (brief, sections 6 and 11): number check, fallbacks, answer parsing.

No real API call is made: a fake client stands in for Gemini or Claude, so these run with no key.
The LLM tests run once per provider (config.yaml -> llm.provider).
"""
import copy
import json
from types import SimpleNamespace

import pytest

from src.dialogue import build_question, parse_free_text, rule_based_parse
from src.explain import (LLM, TEMPLATE, explain, numbers_not_in_payload, numbers_ok,
                         results_payload, template_why)
from src.recommend import TripInputs, load_config, load_sights, recommend

CFG = load_config()
SIGHTS = load_sights(CFG)


class FakeClient:
    """Mimics both SDKs, returning `reply` (dict -> JSON text) or raising `error`:
    Claude: client.beta.messages.create(...)   Gemini: client.models.generate_content(...).
    stop_reason "end_turn" = a normal answer; anything else = refused / cut off."""

    def __init__(self, reply=None, error=None, stop_reason="end_turn"):
        self.reply, self.error, self.stop_reason, self.calls = reply, error, stop_reason, 0
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.models = SimpleNamespace(generate_content=self._generate_content)

    def _create(self, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        block = SimpleNamespace(type="text", text=json.dumps(self.reply))
        return SimpleNamespace(stop_reason=self.stop_reason, content=[block])

    def _generate_content(self, **kwargs):
        self.calls += 1
        self.kwargs = kwargs
        if self.error:
            raise self.error
        finish = "FinishReason.STOP" if self.stop_reason == "end_turn" else "FinishReason.SAFETY"
        return SimpleNamespace(candidates=[SimpleNamespace(finish_reason=finish)],
                               text=json.dumps(self.reply))


@pytest.fixture(params=["gemini", "anthropic"])
def cfg(request):
    c = copy.deepcopy(CFG)
    c["llm"]["provider"] = request.param
    return c


@pytest.fixture(scope="module")
def payload():
    inp = TripInputs(stay_budget_eur=1000, guests=4, value_of_time_eur_per_hour=20,
                     mobility="walk_ok", sight_ids=SIGHTS["sight_id"].tolist()[:7])
    return results_payload(recommend(inp, CFG))


# ------------------------------------------------------------------ number check
def test_template_passes_the_number_check(payload):
    for text in template_why(payload).values():
        assert numbers_ok(text, payload), numbers_not_in_payload(text, payload)


def test_invented_number_is_caught(payload):
    assert numbers_not_in_payload("You save €999.99 and 37 minutes.", payload) == ["999.99", "37"]


def test_rounding_is_allowed(payload):
    total = payload["results"][0]["total_cost_eur"]
    assert numbers_ok(f"about €{round(total)} in total", payload)


def test_negative_difference_written_as_positive(payload):
    d = payload["results"][1]["vs_cheapest"]["total_cost_eur"]
    assert numbers_ok(f"€{abs(d):.2f} {'less' if d < 0 else 'more'}", payload)


def test_digits_inside_listing_names_are_allowed():
    p = {"results": [{"name": "Flat near Ponte 25 de Abril"}]}
    assert numbers_ok("Close to the 25 de Abril bridge.", p)


# ------------------------------------------------------------------ fallbacks
def test_no_key_and_no_client_uses_templates(payload, cfg, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    out = explain(payload, cfg)
    assert set(out["source"].values()) == {TEMPLATE}
    assert out["texts"] == template_why(payload)


def test_api_error_uses_templates(payload, cfg):
    out = explain(payload, cfg, client=FakeClient(error=ConnectionError("offline")))
    assert set(out["source"].values()) == {TEMPLATE}
    assert "failed" in out["note"]


def test_refusal_uses_templates(payload, cfg):
    out = explain(payload, cfg, client=FakeClient(reply={"why": []}, stop_reason="refusal"))
    assert set(out["source"].values()) == {TEMPLATE}


def test_good_paragraph_kept_bad_paragraph_replaced(payload, cfg):
    r1, r2 = payload["results"][0], payload["results"][1]
    good = f"Best overall: €{r1['total_cost_eur']:.2f} for the whole trip."
    bad = "Saves you 777 minutes a day!"  # 777 is not in the results (a made-up figure)
    out = explain(payload, cfg, client=FakeClient(reply={"why": [
        {"rank": 1, "text": good}, {"rank": 2, "text": bad}]}))
    assert out["texts"][1] == good and out["source"][1] == LLM
    assert out["texts"][2] == template_why(payload)[2] and out["source"][2] == TEMPLATE
    assert "1 paragraph(s) failed" in out["note"]


def test_llm_output_never_contains_a_number_absent_from_the_payload(payload, cfg):
    # Brief, section 11: whatever Claude returns, the shown text passes the check.
    junk = [{"rank": r, "text": t} for r, t in enumerate(
        ["€1 off", "42 minutes", "save 12.5%", "€0.01 more", "nothing numeric here"], start=1)]
    out = explain(payload, cfg, client=FakeClient(reply={"why": junk}))
    for text in out["texts"].values():
        assert numbers_ok(text, payload)


# ------------------------------------------------------------------ free-text answers
@pytest.mark.parametrize("rule,text,expected", [
    ("R1", "I love museums and old churches", "culture"),
    ("R1", "bars and fado at night", "nightlife"),
    ("R1", "something by the river", "beaches_river"),
    ("R1", "no idea", None),
    ("R2", "maybe 15 euros", 10),       # nearest option, lower on a tie
    ("R2", "I'd pay 18", 20),
    ("R2", "nothing, time is free", 0),
    ("R3", "my knees are bad, please minimise it", "minimise_walking"),
    ("R3", "walking is fine", "walk_ok"),
    ("R4", "yes, two bedrooms please", True),
    ("R4", "not needed, we can share", False),
])
def test_rule_based_parse(rule, text, expected):
    assert rule_based_parse(build_question(rule, SIGHTS), text) == expected


def test_llm_answer_mapping_and_fallback(cfg, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    q = build_question("R2", SIGHTS)
    assert parse_free_text(q, "whatever", cfg, client=FakeClient(reply={"choice": "€20"})) == (20, "llm")
    # The LLM says "unclear" -> keyword rules -> 18 snaps to 20.
    assert parse_free_text(q, "18", cfg, client=FakeClient(reply={"choice": "unclear"})) == (20, "rules")
    # No key, no client: rules only, never calls the API.
    assert parse_free_text(q, "hmm", cfg) == (None, "unclear")


def test_gemini_request_uses_json_schema_and_configured_model(payload):
    c = copy.deepcopy(CFG)
    c["llm"]["provider"] = "gemini"
    fake = FakeClient(reply={"why": []})
    explain(payload, c, client=fake)
    assert fake.kwargs["model"] == CFG["llm"]["gemini_model"]
    conf = fake.kwargs["config"]
    assert conf.response_mime_type == "application/json" and conf.response_json_schema["required"] == ["why"]
    assert json.loads(fake.kwargs["contents"]) == payload  # Gemini sees only the results JSON


def test_key_name_follows_the_provider(monkeypatch):
    from src.explain import key_env, llm_available
    c = copy.deepcopy(CFG)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    c["llm"]["provider"] = "gemini"
    assert key_env(c) == "GEMINI_API_KEY" and not llm_available(c)  # Claude's key does not count
    monkeypatch.setenv("GEMINI_API_KEY", "y")
    assert llm_available(c)
