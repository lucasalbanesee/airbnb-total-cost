"""The "why" paragraph for each result (brief, section 6): template text, optionally
reworded by an LLM (Gemini or Claude, `config.yaml` -> llm.provider), with a number check.

How it works
1. `results_payload(res)` turns the engine result into a small JSON-able dict. This is the
   ONLY thing the LLM sees, and the only source of numbers it may use.
2. `template_why(payload)` writes one paragraph per listing from that dict (no LLM).
3. `explain(payload, cfg)` asks the LLM to write the same paragraphs in friendlier words.
4. `numbers_ok(text, payload)` checks that every number in a paragraph appears in the payload
   (rounding allowed). Any paragraph that fails is replaced by its template.
If the provider's API key is not set, or the call fails in any way, the template is used.
"""
import json
import os
import re

TEMPLATE, LLM = "template", "llm"

# A number in text: "1,040.50", "56.6", "3". The comma form only counts as a thousands
# separator when followed by exactly 3 digits, so "56,60" is read as two numbers (and fails).
NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


# ---------------------------------------------------------------- 1. the payload
def _listing(row) -> dict:
    return {
        "name": str(row["name"]),
        "neighbourhood": str(row["neighbourhood_cleansed"]),
        "room_type": str(row["room_type"]),
        "price_per_night_eur": round(float(row["price"]), 2),
        "stay_cost_eur": round(float(row["stay_cost"]), 2),
        "transport_cost_eur": round(float(row["transport_cost"]), 2),
        "time_cost_eur": round(float(row["time_cost"]), 2),
        "total_cost_eur": round(float(row["total_cost"]), 2),
        "cash_cost_eur": round(float(row["cash_cost"]), 2),
        "travel_hours": round(float(row["travel_hours"]), 2),
        "transit_trips": int(row["transit_legs"]),
    }


def results_payload(res: dict) -> dict:
    """Everything the explanation may talk about. Differences are 'this listing minus the
    cheapest-per-night listing' (negative = this listing is lower)."""
    inp, cheap = res["inputs"], res["cheapest"]
    results = []
    for rank, (_, row) in enumerate(res["top5"].iterrows(), start=1):
        item = {"rank": rank, **_listing(row),
                "is_cheapest_per_night": bool(row["id"] == cheap["id"]),
                "over_budget": bool(row["over_budget"])}
        item["vs_cheapest"] = {
            k: round(float(row[c] - cheap[c]), 2) for k, c in [
                ("stay_cost_eur", "stay_cost"), ("transport_cost_eur", "transport_cost"),
                ("time_cost_eur", "time_cost"), ("total_cost_eur", "total_cost"),
                ("cash_cost_eur", "cash_cost"), ("travel_hours", "travel_hours")]}
        results.append(item)
    return {
        "trip": {"nights": inp.nights, "guests": inp.guests,
                 "value_of_time_eur_per_hour_per_person": inp.value_of_time_eur_per_hour,
                 "fare_per_trip_eur": res["params"].fare_per_trip_eur,
                 "listings_compared": int(res["n_candidates"])},
        "cheapest_per_night": _listing(cheap),
        "results": results,
    }


# ---------------------------------------------------------------- 2. template (no LLM)
def _more_less(x: float, unit_before: str = "€", unit_after: str = "", decimals: int = 2) -> str:
    if round(x, decimals) == 0:
        return "the same"
    return f"{unit_before}{abs(x):,.{decimals}f}{unit_after} {'more' if x > 0 else 'less'}"


def template_one(r: dict) -> str:
    text = (f"€{r['price_per_night_eur']:,.2f} per night. Stay €{r['stay_cost_eur']:,.2f} + transport "
            f"€{r['transport_cost_eur']:,.2f} ({r['transit_trips']} public-transport "
            f"trip{'' if r['transit_trips'] == 1 else 's'}) + time "
            f"€{r['time_cost_eur']:,.2f} ({r['travel_hours']:.2f} hours of travel) = "
            f"€{r['total_cost_eur']:,.2f} in total.")
    if r["is_cheapest_per_night"]:
        return text + " This is the cheapest listing per night."
    d = r["vs_cheapest"]
    return text + (f" Compared with the cheapest listing: stay {_more_less(d['stay_cost_eur'])}, "
                   f"transport {_more_less(d['transport_cost_eur'])}, travel time "
                   f"{_more_less(d['travel_hours'], '', ' hours')}, total "
                   f"{_more_less(d['total_cost_eur'])}.")


def template_why(payload: dict) -> dict[int, str]:
    return {r["rank"]: template_one(r) for r in payload["results"]}


# ---------------------------------------------------------------- 4. number check
def _numbers_in(obj) -> list[float]:
    """Every number in the payload: numeric values AND digits inside strings (e.g. a listing
    called 'Room 25 de Abril'), so quoting a name never fails the check."""
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in _numbers_in(v)]
    if isinstance(obj, list):
        return [n for v in obj for n in _numbers_in(v)]
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [abs(float(obj))]  # "EUR 56 less" is how a difference of -56 is written
    if isinstance(obj, str):
        return [float(m.replace(",", "")) for m in NUMBER_RE.findall(obj)]
    return []


def numbers_not_in_payload(text: str, payload: dict) -> list[str]:
    """Numbers in `text` that are not a rounding of some number in the payload."""
    allowed = _numbers_in(payload)
    bad = []
    for token in NUMBER_RE.findall(text):
        value = float(token.replace(",", ""))
        decimals = len(token.split(".")[1]) if "." in token else 0
        # Allowed if some payload number rounds to exactly this value at the precision written.
        if not any(abs(round(a, decimals) - value) < 1e-9 for a in allowed):
            bad.append(token)
    return bad


def numbers_ok(text: str, payload: dict) -> bool:
    return not numbers_not_in_payload(text, payload)


# ---------------------------------------------------------------- 3. optional LLM
SYSTEM_PROMPT = """You explain Airbnb search results to a traveller planning a trip to Lisbon.
You receive the calculated results as JSON. For each listing in "results", write one short,
friendly paragraph (at most 60 words) saying why it ranks where it does on TOTAL trip cost
(stay + public transport + the value of the traveller's time), compared with the cheapest
listing per night.

Rules about numbers, which are checked automatically:
- Use only numbers that appear in the JSON. You may round them (e.g. 56.6 -> 57).
- Write every other quantity in words ("two", "first", "a few"), never as digits.
- Do not calculate new numbers (no sums, percentages, per-day or per-person figures).
- Use € for euros.
Be honest: if the cheapest listing is the better deal, say so."""

WHY_SCHEMA = {
    "type": "object",
    "properties": {
        "why": {"type": "array", "items": {
            "type": "object",
            "properties": {"rank": {"type": "integer"}, "text": {"type": "string"}},
            "required": ["rank", "text"], "additionalProperties": False}},
    },
    "required": ["why"], "additionalProperties": False,
}


KEY_ENV = {"gemini": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
PROVIDER_NAME = {"gemini": "Gemini", "anthropic": "Claude"}


def key_env(cfg: dict) -> str:
    """Name of the environment variable that holds the chosen provider's API key."""
    return KEY_ENV[cfg["llm"]["provider"]]


def llm_name(cfg: dict) -> str:
    return PROVIDER_NAME[cfg["llm"]["provider"]]


def llm_available(cfg: dict) -> bool:
    # Brief, section 6: without the provider's key the app uses templates and keyword rules.
    return bool(os.environ.get(key_env(cfg)))


def ask_llm_json(system: str, user: str, schema: dict, cfg: dict, client=None) -> dict:
    """One LLM call that must return JSON matching `schema`. Raises on any problem;
    callers catch everything and fall back to rule-based / template output."""
    if cfg["llm"]["provider"] == "gemini":
        return _ask_gemini_json(system, user, schema, cfg, client)
    return _ask_claude_json(system, user, schema, cfg, client)


def _ask_gemini_json(system: str, user: str, schema: dict, cfg: dict, client=None) -> dict:
    # Google's `google-genai` package; imported here so the app runs even if it is missing.
    from google import genai
    from google.genai import types

    llm = cfg["llm"]
    client = client or genai.Client(
        api_key=os.environ[KEY_ENV["gemini"]],
        http_options=types.HttpOptions(timeout=llm["timeout_seconds"] * 1000,  # milliseconds
                                       retry_options=types.HttpRetryOptions(attempts=2)))
    response = client.models.generate_content(
        model=llm["gemini_model"],
        contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=llm["max_tokens"],
            response_mime_type="application/json",
            response_json_schema=schema,
        ),
    )
    finish = str(response.candidates[0].finish_reason) if response.candidates else "none"
    if "STOP" not in finish or not response.text:  # blocked, max tokens, empty...
        raise RuntimeError(f"finish_reason={finish}")
    return json.loads(response.text)


def _ask_claude_json(system: str, user: str, schema: dict, cfg: dict, client=None) -> dict:
    import anthropic  # imported here so the app runs even if the package is missing

    llm = cfg["llm"]
    client = client or anthropic.Anthropic(timeout=llm["timeout_seconds"], max_retries=1)
    response = client.beta.messages.create(
        model=llm["model"],
        max_tokens=llm["max_tokens"],
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": llm["effort"], "format": {"type": "json_schema", "schema": schema}},
        # If the model declines, Anthropic re-runs the request on a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason != "end_turn":  # refusal, max_tokens, ...
        raise RuntimeError(f"stop_reason={response.stop_reason}")
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def explain(payload: dict, cfg: dict, client=None) -> dict:
    """Return {"texts": {rank: paragraph}, "source": {rank: "llm"|"template"}, "note": str}."""
    templates = template_why(payload)
    source = {rank: TEMPLATE for rank in templates}
    name = llm_name(cfg)
    if client is None and not llm_available(cfg):
        return {"texts": templates, "source": source, "note": "No API key set: template text."}
    try:
        data = ask_llm_json(SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False),
                               WHY_SCHEMA, cfg, client)
    except Exception as e:  # any failure (network, refusal, bad JSON...) -> templates
        return {"texts": templates, "source": source,
                "note": f"{name} call failed ({type(e).__name__}): template text."}

    texts = dict(templates)
    rejected = 0
    for item in data.get("why", []):
        rank, text = item.get("rank"), str(item.get("text", "")).strip()
        if rank not in texts or not text:
            continue
        if numbers_ok(text, payload):
            texts[rank], source[rank] = text, LLM
        else:
            rejected += 1  # keep the template for this listing
    note = f"Written by {name}; every number checked against the results."
    if rejected:
        note += f" {rejected} paragraph(s) failed the number check and use the template instead."
    return {"texts": texts, "source": source, "note": note}
