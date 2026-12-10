# Project brief: Airbnb Total Trip Cost Agent (Lisbon prototype)

This file is the single source of truth for the project. Read it fully at the start of every session.
Course: AI in Business (Nova SBE), company: Airbnb. Owner of the prototype: Lucas.
Hard date: screenshots and a recorded demo must exist by **7 December 2026** (presentation on 10 December). Report due 23 December.

---

## 0. Working rules for Claude Code (read first)

1. **Never invent data.** No made-up prices, fares, coordinates, opening hours or statistics. If a value is not in a file we have or from a source you can cite, write `TO_VERIFY` and tell me.
2. **Every number shown in the app must be traceable** to a formula in `README.md` and a value in `config.yaml` or `data/`. If you add a parameter, document it in both places.
3. **Work in milestones (section 10).** At the end of each milestone, STOP, summarise what you did, show how to run it, list anything flagged `TO_VERIFY`, and wait for my OK.
4. The owner's coding level is intermediate and the rest of the team is weak. Prefer simple, readable Python over clever code. Comment the *why*, not the *what*.
5. Do not add features outside section 8 (MVP scope) without asking.
6. If something in this brief is wrong or impossible (e.g. a column does not exist in the data), say so before working around it.

---

## 1. Product goal and target user

**Goal:** For a guest planning a trip to Lisbon, rank Airbnb listings by the **total cost of the trip** (nightly price + transport to the sights they want + the value of their time), explain each ranking with plain numbers, and recommend the cheaper stay whenever it is the better deal.

**Thesis being tested (a hypothesis, not a fact):** comparing listings on nightly price alone can mislead guests, because location changes transport cost and time. The prototype must be able to show both outcomes: cases where a pricier, better-located stay wins, and cases where the cheaper stay wins.

**Target user:** a leisure guest (solo, couple, friends, family) visiting Lisbon for 2–7 nights, price-aware, with a list of sights they want to see.

---

## 2. User flow

1. **Inputs form** (section 3): nights, guests, stay budget, chosen sights (or interest tags), value of time, mobility.
2. **Short questions (max 3).** Asked only when a rule below fires. Each answer must change a parameter. Stop when no rule fires or after 3 questions, or when the user clicks "Skip, show results".
   - R1: no sights chosen → "What do you want to do most? (culture / viewpoints / nightlife / beaches-river / food markets)" → preselects sights by tag.
   - R2: value of time left at default → "If a better location saved you 1 hour of travel per day, how much would you pay for that per person? (€0 / €5 / €10 / €20)" → sets `value_of_time_eur_per_hour`.
   - R3: mobility not set → "Are steep streets and long walks fine, or do you prefer to minimise walking?" → sets `max_walk_km` (see config).
   - R4: guests ≥ 3 and no room type set → "Do you need separate bedrooms?" → filters `room_type`/`bedrooms`.
3. **Calculation** (section 4) for every candidate listing.
4. **Results page:**
   - Top 5 listings by total trip cost, each with a cost breakdown (stay / transport / time) and a cash-only total (stay + transport).
   - **Comparison card:** the cheapest-nightly-price listing in the candidate set vs. the best total-cost listing, with the difference in each component.
   - **Honest verdict:** if the cheaper stay has the lower total, say so explicitly ("Stay with the cheaper listing; the better location is not worth it for your trip").
   - **One map with a switch** (changed by Lucas on 2026-12-10, was two maps side by side): listings coloured by total trip cost for this user, or by nightly price.
   - **Day-by-day plan** for the top listing (section 5).
   - A "How this is calculated" expander listing every assumption used.

---

## 3. Inputs schema

| Field | Type | Validation | Default |
|---|---|---|---|
| `nights` | int | 1–14 | 4 |
| `guests` | int | 1–8 | 2 |
| `stay_budget_eur` | float | > 0, total for the whole stay | required |
| `premium_window_eur` | float | 0–100 | 40 (plan says "€30–40 above budget") |
| `sight_ids` | list[str] | ids from `data/sights.csv`, 1–20 | empty → triggers R1 |
| `interest_tags` | list[str] | from fixed tag list | empty |
| `value_of_time_eur_per_hour` | float | 0–50, per person | 10 (flag as assumption) → triggers R2 if untouched |
| `mobility` | enum | `walk_ok` / `minimise_walking` | unset → triggers R3 |
| `room_type` | enum | values present in data | any |

---

## 4. Cost model (the core; must be deterministic and documented)

Candidate set: active listings with `accommodates >= guests`, valid price and coordinates, and `price_per_night * nights <= stay_budget_eur + premium_window_eur`.

For listing L:

```
stay_cost       = price_per_night(L) * nights
legs            = all legs of the day-by-day route starting and ending at L (section 5)
for each leg:
    d_km        = distance (routing mode, below)
    if d_km <= max_walk_km:  mode = walk,    fare = 0,                     t = d_km * detour / walk_speed
    else:                    mode = transit, fare = fare_per_trip,         t = d_km * detour / transit_speed + transit_wait
transport_cost  = sum(fare over transit legs) * guests
travel_hours    = sum(t over legs)
time_cost       = travel_hours * value_of_time_eur_per_hour * guests
total_cost      = stay_cost + transport_cost + time_cost
cash_cost       = stay_cost + transport_cost
```

Rank by `total_cost`. Always display `cash_cost` next to it, because time cost is not money the guest pays.

**Routing modes:**
- `straight_line` (default, must work offline): haversine distance × `detour_factor`. Label it as an approximation in the UI.
- `google_routes` (optional, only if I provide an API key): precompute and cache transit times for a fixed sample of listings × sights in `data/processed/routes_cache.parquet`. Never call the API live during the demo.

**All parameters live in `config.yaml`:** `walk_speed_kmh`, `transit_speed_kmh`, `transit_wait_min`, `detour_factor`, `max_walk_km` per mobility level, `fare_per_trip_eur`, `premium_window_eur`, default value of time.
- `fare_per_trip_eur` must come from the official Lisbon transport operator site (cite URL + date accessed). Until verified it is `TO_VERIFY` and the UI must show a warning.
- Speeds, wait time and detour factor are **assumptions**: label them as such in `config.yaml` comments and in the "How this is calculated" expander.

**Known limitation to surface in the UI:** Inside Airbnb prices may not include cleaning or service fees. Check what the `price` field represents in the data dictionary and state it.

---

## 5. Itinerary logic (calculated, not generated)

1. Group the chosen sights into `nights` days (or fewer if few sights) by geographic proximity (k-means on lat/lon, or a simple greedy method; max ~6 sights per day). The clustering is independent of the listing, so all listings are compared on the same plan.
2. For each listing and each day, order the sights to minimise travel time from and back to the listing (brute force for ≤ 6 sights, otherwise nearest neighbour + 2-opt).
3. Output per day: ordered stops, legs with mode, distance, time, fare, plus `visit_minutes` from `sights.csv`.

---

## 6. Conversation layer (light LLM with rule-based fallback)

- The questions in section 2 are rule-based. The LLM is optional and only (a) rephrases the questions naturally, (b) maps free-text answers to the allowed values, and (c) writes the "why" paragraph for each result.
- The LLM receives the calculated results as JSON and **may only use numbers from that JSON**. After generation, check with a regex that every number in the text appears in the JSON (allowing rounding). If the check fails, or no API key is set, or the call errors, use the template text instead.
- Provider: **Gemini API free tier** via the `google-genai` package, key from `GEMINI_API_KEY` (changed by Lucas on 2026-12-10, to avoid API cost). The Anthropic path (`anthropic` package, `ANTHROPIC_API_KEY`) is kept and selected with `llm.provider` in `config.yaml`. The app must run fully with no key set.

---

## 7. Data sources

1. **Inside Airbnb, Lisbon** (insideairbnb.com, "Get the data"): `listings.csv.gz` (detailed). Download manually or by script into `data/raw/`. Record snapshot date and licence in `README.md`.
   - First task: inspect the actual columns. Expected but **not assumed**: `id`, `name`, `latitude`, `longitude`, `neighbourhood_cleansed`, `room_type`, `accommodates`, `bedrooms`, `price`, `review_scores_rating`, `number_of_reviews`, `availability_365`, `listing_url`.
   - Report: row count, % missing price, price distribution, outliers. **If more than ~30% of prices are missing, stop and tell me.**
   - Cleaning rules (document all): parse price to float, drop missing price/coords, drop prices outside a sane range (report how many), keep listings with ≥ 1 review and availability > 0.
2. **`data/sights.csv`** (hand-curated, 15–20 free or cheap Lisbon sights): `sight_id, name, lat, lon, price_eur, price_source_url, tags, visit_minutes, visit_minutes_is_assumption`.
   - Coordinates from OpenStreetMap or the official site. Prices from official sites with URL. If you cannot verify, leave `TO_VERIFY`; do not guess. `visit_minutes` is an assumption and flagged.
3. Optional: Google Routes API cache (section 4).

---

## 8. MVP scope

**In scope:** Lisbon only; inputs + max 3 questions; cost model; ranking; comparison card + honest verdict; one map (total cost / nightly price switch); day-by-day plan; "How this is calculated" expander; persona experiment script; exported figures for the report.

**Persona experiment (`src/experiment.py`):** 5 synthetic personas (e.g. backpacker solo 3 nights low budget; couple city break 4 nights mid budget; family of 4, 5 nights, minimise walking; friends group nightlife; older couple culture, minimise walking). For each, sweep value of time from 0 to 30 €/h and record: whether the best-total listing is pricier than the cheapest, and the **break-even value of time** at which the pricier stay starts winning. Output `outputs/persona_results.csv` and a chart. Clearly labelled as simulated profiles, not real users.

**Out of scope (do not build):** other cities, live availability or booking, paid Experiences, split stays across two listings, sponsored listings, user accounts, deployment beyond local or Streamlit Community Cloud, GenAI analysis of reviews.

---

## 9. Tech stack

- Python 3.11+, `pandas`, `numpy`, `scikit-learn` (k-means), `pyyaml`.
- UI: **Streamlit** (one Python file for the app, no frontend code).
- Maps: `folium` + `streamlit-folium` (no API token needed).
- Charts: `plotly` or `matplotlib`.
- Optional: `google-genai` (Gemini), `anthropic`, `googlemaps` or plain `requests` for Routes.
- Tests: `pytest`.

Why: everything stays in Python, runs locally with `streamlit run app.py`, and a weak-coding team can read it.

---

## 10. Folder structure and milestones

```
airbnb-total-cost/
├── CLAUDE.md                 # this brief
├── README.md                 # how to run + every formula + every assumption + sources
├── config.yaml
├── requirements.txt
├── app.py                    # Streamlit app
├── data/
│   ├── raw/                  # Inside Airbnb files (not committed if large)
│   ├── sights.csv
│   └── processed/
├── src/
│   ├── load_data.py          # load + clean + data quality report
│   ├── routing.py            # distances, legs, modes
│   ├── itinerary.py          # day clustering + route ordering
│   ├── cost_model.py         # total cost per listing
│   ├── recommend.py          # candidate set, ranking, comparison, verdict
│   ├── dialogue.py           # question rules + answer parsing
│   ├── explain.py            # templates + optional LLM + number check
│   ├── maps.py
│   └── experiment.py         # persona sweep
├── tests/
└── outputs/                  # figures and CSVs for the report
```

**Milestones (stop after each for my review):**
- **M1 Data:** project setup, load and clean Inside Airbnb Lisbon, data quality report (`outputs/data_quality.md`). Draft `sights.csv` with sources and `TO_VERIFY` flags.
- **M2 Engine:** `routing`, `itinerary`, `cost_model`, `recommend` with unit tests, runnable from a script for one hard-coded persona; print a worked example.
- **M3 App:** Streamlit UI with inputs, rule-based questions, results, comparison card, verdict, maps, plan, assumptions expander. No LLM yet.
- **M4 LLM layer:** optional explanation and answer parsing with the number check and fallback.
- **M5 Experiment and outputs:** persona sweep, charts, screenshots list, worked examples for the report (one where the pricier stay wins, one where the cheaper stay wins).

---

## 11. Acceptance criteria

- `streamlit run app.py` works on a fresh machine following `README.md`, with no API keys.
- Every number in the UI can be reproduced by hand from `README.md` formulas and `config.yaml`.
- With a value of time of 0, the best-total listing is never more expensive in cash than the cheapest listing unless its transport cost is lower; tests prove the formula.
- The app produces at least one documented case where the pricier stay wins and one where the cheaper stay wins.
- No `TO_VERIFY` value is shown in the UI without a visible warning.
- The LLM text never contains a number absent from the results JSON (tested).

## 12. Test scenarios (expected behaviour, not expected numbers)

1. **Backpacker, 1 guest, 3 nights, low budget, value of time €0:** ranking should be close to the nightly-price ranking; verdict likely "cheaper stay".
2. **Couple, 4 nights, mid budget, value of time €20, many central sights:** a more central, pricier listing should be able to win; comparison card shows time saved.
3. **Family of 4, 5 nights, minimise walking:** more legs become transit, so transport cost scales with 4 guests; location matters more.
4. **Sights spread far apart (e.g. Belém + centre + Parque das Nações):** itinerary groups them by area; total cost differences between listings grow.
5. **No sights chosen, everything default:** rules R1–R3 fire, max 3 questions, then results.

## 13. Known risks and open questions

- Inside Airbnb price completeness and what `price` includes (fees). Check in M1.
- Straight-line distance ignores Lisbon hills and the real transit network: biased estimates. Shown as a limitation; Google Routes cache is the optional fix.
- Value of time is subjective and drives results. The persona sweep makes this explicit instead of hiding it.
- Fare structure (single ticket vs. day pass) changes transport cost; start with single-trip fare, note day-pass as a limitation.
- Snapshot data, not live availability: the demo shows the method, not bookable results.
