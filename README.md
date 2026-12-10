# Airbnb Total Trip Cost Agent: Lisbon prototype

Ranks Lisbon Airbnb listings by **total trip cost** (stay + transport + value of time) instead of nightly price alone.
Project brief: [CLAUDE.md](CLAUDE.md). Status: **M1–M5 done** (data, engine, app, optional LLM layer, persona experiment and report outputs).

## How to run

```
pip install -r requirements.txt
python -m src.load_data          # cleans listings, writes outputs/data_quality.md
python -m src.run_example        # worked example for one persona
python -m pytest -q              # unit tests
python -m src.experiment         # persona sweep + chart + worked examples (outputs/)
streamlit run app.py             # the app (opens http://localhost:8501), no API key needed
```

`data/processed/listings_clean.csv` must exist before starting the app (run `python -m src.load_data` once).

**Optional: LLM explanations (Gemini, free tier).** The app works fully without an API key. To let
Gemini reword the "why" paragraphs and understand typed answers, get a free key at
https://aistudio.google.com (Get API key) and set it in the same terminal before starting the app
(PowerShell): `$env:GEMINI_API_KEY = "..."` then `streamlit run app.py`. Never commit the key.
To use Claude instead, set `llm.provider: anthropic` in `config.yaml` and `ANTHROPIC_API_KEY`.

If `data/raw/listings.csv.gz` is missing, download it from the URL in `config.yaml` (`data.listings_url`) into `data/raw/`.

`python -m src.geocode_sights` re-runs the OpenStreetMap lookup used to build `data/sights.csv` (needs internet; not needed to run the app).

## Put it online (Streamlit Community Cloud, free)

The repository already contains everything the app needs (`data/processed/listings_clean.csv` is
committed; the raw Inside Airbnb file is not, and is not needed online).

1. On github.com create an **empty** repository (no README), e.g. `airbnb-total-cost`. Private is fine.
2. From this folder: `git remote add origin https://github.com/<user>/airbnb-total-cost.git` then
   `git push -u origin main` (a browser window asks you to sign in to GitHub the first time).
3. On https://share.streamlit.io sign in with GitHub → **Create app** → pick the repository,
   branch `main`, main file `app.py`; under *Advanced settings* choose Python **3.11**. Deploy.
4. Optional, for LLM explanations: in the app's *Settings → Secrets* add
   `GEMINI_API_KEY = "..."` (or `ANTHROPIC_API_KEY` if `llm.provider` is `anthropic`). Streamlit passes top-level secrets to the app as environment
   variables, which is where the app looks. Without it the app uses template text.

Checked before deploying: all tests pass in a clean environment built only from `requirements.txt`,
with no API key (`tests/test_app.py` drives the real app end to end).

## Data sources

| Source | What | Licence / access |
|---|---|---|
| Inside Airbnb, Lisbon, snapshot **2026-09-19** ([get the data](https://insideairbnb.com/get-the-data/)) | `listings.csv.gz` (detailed), 25,020 listings, 90 columns | CC BY 4.0; downloaded 2026-11-24 |
| Inside Airbnb [data dictionary](https://docs.google.com/spreadsheets/d/1iWCNJcSutYqpULSQHlNyGInUvHg2BoUGoNRIGa6Szc4/edit) | meaning of `price` | accessed 2026-11-24 |
| OpenStreetMap via Nominatim | sight coordinates (`coord_source_url` per row) | ODbL; accessed 2026-11-24 |
| Official sight websites | ticket prices (`price_source_url` per row) | accessed 2026-11-24 |
| Carris [prices table 2026](https://www.carris.pt/en/discover/prices-table-2026/) | Santa Justa fare; candidate transit fares for M2 | accessed 2026-11-24 |
| Lisbon City Council, [list of the 24 parish councils](https://www.lisboa.pt/espacos-e-servicos/cat/juntas-de-freguesia) | correct parish spellings (`data/lisbon_parishes.csv`) | accessed 2026-11-24 |
| ANMP (national association of municipalities), [Lisbon district municipalities](https://www.anmp.pt/anmp/pro/mun1/mun101w2.php?dis=11) | correct municipality spellings (`data/lisbon_municipalities.csv`) | accessed 2026-11-24 |

### What `price` means
Data dictionary: *"daily price in local currency. NOTE: the $ sign is a technical artifact of the export"*. The snapshot's `price_quote_raw` JSON confirms currency **EUR**.
The price is a quote for one specific check-in date, and `cleaning_fee` / `service_fee` are almost always null in the quotes.
**Whether fees are included is not confirmed.** Across ~22,000 quotes the line items never show an Airbnb service fee, show a cleaning fee only twice, and show taxes in about 1 in 12. That fits fees being excluded *or* already built into the price; the data cannot tell which. The UI warns that checkout may cost more.

## Cleaning rules (`src/load_data.py`, applied in order)

1. Parse `price` to float (strip `$` and `,`).
2. Drop missing price (2,977 rows) and missing coordinates (0).
3. Drop prices outside **20-1000 EUR/night** (26 below, 230 above). *Assumption*; see `config.yaml`.
4. Keep `number_of_reviews >= 1` (removes 2,266).
5. Keep `availability_365 > 0` (removes 55).
6. Keep municipality `Lisboa` only (removes 5,975; Lucas's decision).
7. Drop listings whose price was quoted for a stay of 28+ nights (removes 441). Those quotes carry the
   monthly discount (`is_monthly_priced = true`), so they are not comparable with a short trip. Found in the data by Claude.
8. Drop `room_type == "Shared room"` (removes 51). They are dorm beds priced per bed, not per group. Lucas's decision.
9. Drop hostel, dorm and bunk-bed **rooms** (removes 82; entire homes are never dropped): property type
   contains "hostel", or the title contains the whole word hostel(s), dorm(s), bunk/bunkbed or beliche(s)
   (`cleaning.hostel_*` in `config.yaml`). They are not comparable with a normal stay, and some are dorm
   beds priced per bed under another room type ("Yes! Lisbon Hostel 6 Bed Mixed Dorm" was a "Room in
   boutique hotel"). Whole words only, so "Dormir no veleiro" (a boat) stays. Lucas asked for it; Claude wrote the rule.

Result: **12,917 listings**. Full report: [outputs/data_quality.md](outputs/data_quality.md).

**Parish names.** The Inside Airbnb export drops accented letters from `neighbourhood_cleansed`
("Belm", "So Vicente"; its own `neighbourhoods.csv` has the same damage). After cleaning, each name
is replaced by the official parish whose name gives the same text once its accented letters are
dropped (`fix_neighbourhood_names`; 8 of 24 names restored). The script stops if any name has no match.
Listing titles (`name`) are not affected. The same method (ignoring capital letters) gives the official
spelling of the 16 municipalities in the data quality report (`municipality_names`, e.g. "Lourinh" →
"Lourinhã", "Sobral De Monte Agrao" → "Sobral de Monte Agraço"). The municipality filter itself
still compares the export's own names (`Lisboa` is undamaged).

## Sights (`data/sights.csv`)

15 hand-curated sights. Five more (LX Factory, Mercado da Ribeira, Mercado de Campo de Ourique, Feira da Ladra, Museu Gulbenkian) were dropped on 2026-11-24 because their price or opening status could not be verified. Columns: `sight_id, name, lat, lon, price_eur, price_status, price_source_url, tags, visit_minutes, visit_minutes_is_assumption, coord_source_url, notes`.

- `price_status`: `verified` (price read on the official site), `public_space_no_ticket` (outdoor public square, street, viewpoint or garden), or `TO_VERIFY`.
- `tags` (separated by `;`): `culture`, `viewpoints`, `nightlife`, `beaches_river`. (`food_markets` has no sights left after the drop above.)
- `visit_minutes` are **assumptions** (proposed by Claude), flagged in every row.
- Ticket prices are recorded for information. They are **not** in the cost formula, because they are the same whatever listing the guest picks and so do not change the ranking.

## Cost model formulas (`src/routing.py`, `src/itinerary.py`, `src/cost_model.py`)

Every number in the app can be rebuilt with these formulas and `config.yaml`.

**Candidate set** (`recommend.candidate_set`): `accommodates >= guests` and
`price * nights <= stay_budget_eur + premium_window_eur` and `minimum_nights <= nights <= maximum_nights`
(the trip must fit the host's stay limits; added 2026-11-24) (plus optional room-type / ≥2-bedroom filter).
Listings above the budget but inside the premium window are flagged `over_budget`.

**One leg** (straight-line routing mode, an approximation):
```
d_km = haversine(A, B) * detour_factor                  (R = 6371 km)
if d_km <= max_walk_km[mobility]:  walk     hours = d_km / walk_speed_kmh                             fare = 0
else:                              transit  hours = d_km / transit_speed_kmh + transit_wait_min / 60   fare = fare_per_trip_eur
```
Note: the brief's pseudo-code applies the detour factor twice (in `d_km` and again in `t`). We apply it once.

**Days (one area per day):** the chosen sights are grouped by k-means on (lat, lon·cos(lat)),
`random_state = 42`, starting with the fewest days that fit at 6 sights per day, `ceil(n_sights / 6)`.
Then, while a day is a problem and there are fewer days than nights (and than sights), the worst day is
split in two (k-means on that day only). A problem day has more than 6 sights (fixed first) or a sight
more than `max_day_radius_km` = 2 km (assumption) from the day's centre (mean lat/lon). If every night
already has its day, any over-full day gives its sights to the nearest non-full day, and the app says
that some days cover more than one area. Same days for every listing.
History: one day per night split Belém over 3 days; the fewest days mixed areas (Padrão with Pink
Street, 6 km apart). Both fixed 2026-11-24 on Lucas's request.
**Too many sights:** a trip can hold at most 6 × nights sights. With more (e.g. 1 night and the 7
"Culture" sights, or no sights chosen = all 15 with 1-2 nights), the app shows "N sights do not fit in
X night(s)… Choose fewer sights or add nights" instead of results. Before 2026-12-09 this case raised
an uncaught error and crashed the app; found by `src/stress_test.py`, fixed in `recommend.py`.

**Free days (added 2026-12-04):** a stay of N nights has N days out. Every night without a
sightseeing day adds a "Free day: into the city centre": one round trip from the listing to Praça do
Comércio (coordinates from `data/sights.csv`, OpenStreetMap), priced like any other leg.
Why: before, only sightseeing days counted, so 4 central sights on a 4-night stay counted one day of
travel; each extra night raised the price gap between listings but not the travel, so longer stays
made location matter *less*, which is backwards. Settings: `itinerary.free_day_trips`,
`itinerary.free_day_destination` (assumption). Tested in `tests/test_engine.py`.

**Daily route:** listing → all sights of the day → listing, in the order with the **least travel time**
(exact search over every order; at most 6 sights = 720 orders).

**Per listing:**
```
stay_cost      = price * nights
transport_cost = (number of transit legs, all days) * fare_per_trip_eur * guests
travel_hours   = sum of leg hours, all days
time_cost      = travel_hours * value_of_time_eur_per_hour * guests
total_cost     = stay_cost + transport_cost + time_cost      <- ranking key (ties: listing id)
cash_cost      = stay_cost + transport_cost                  <- what the guest actually pays
```
Sight ticket prices are **not** included (identical for every listing, so they cannot change the ranking).

**Comparison card:** "cheapest" = lowest nightly price in the candidate set (ties: lower total, then id);
"best" = rank 1 by total cost. Differences are best − cheapest.
**Verdict:** if they are the same listing → "Your cheapest option is also your best total trip cost: no pricier,
better-located stay is worth it for your trip." Otherwise the better-located listing wins (or "another listing at
the same nightly price", if the prices are equal), and if its cash cost is higher the text says the saving is in
time, not money. The value of time is shown as typed (22.3, not rounded to 22).

**When the cheapest is also the best (added 2026-12-09):** about half of all searches (`src/stress_test.py`,
`outputs/stress_test_summary.md`). The page then never compares a listing with itself. Instead:
- **Closest alternative** = the listing with the lowest total among those with a *higher* nightly price than
  the cheapest. The card shows best vs alternative; differences are alternative − best.
- **Break-even line** = the lowest value of time at which *some* pricier listing would beat the cheapest.
  From the formulas above, total(v) = cash_cost + travel_hours × v × guests, so a pricier listing j ties the
  cheapest c at
  ```
  v = (cash_cost_j − cash_cost_c) / ((travel_hours_c − travel_hours_j) × guests)
  ```
  over pricier listings that save time (travel_hours_j < travel_hours_c); the app shows the minimum, rounded
  **up** to the cent. If no pricier listing saves time, it says the cheapest wins at any value of time; if the
  value is above €50 (the input maximum), it says so; if no pricier listing fits, there is no alternative.
  It can be a different listing from the closest alternative shown, so the text says "a pricier stay".
  Example (3 nights, 1 guest, €750, Culture + Viewpoints, €14/h, walking fine): cheapest = best =
  €23.40/night in Penha de França; closest alternative €30.00/night in Arroios; break-even €14.64 ÷ (0.658 h × 1)
  = **€22.25/h**.

Worked example: `python -m src.run_example` prints a full ranking, comparison, plan and a hand check.

## App (`app.py`, `src/dialogue.py`, `src/maps.py`)

1. **Inputs form**: nights, guests, stay budget (required), premium window, interests or sights,
   value of time, walking preference, room type.
2. **Follow-up questions** (`src/dialogue.py`, max 3, in this order, each only if its rule fires):
   R1 no sights → "What do you want to do most?" (selects every sight with that tag; only tags that
   have sights are offered) · R2 value of time left empty → €0 / €5 / €10 / €20 per hour ·
   R3 walking not set → walking fine / minimise walking · R4 ≥3 guests and no room type →
   separate bedrooms? (yes = whole place with ≥2 bedrooms). "Skip, show results" stops at any time.
3. **Defaults after skipping**: no sights → all sights; no value of time → `default_value_of_time_eur_per_hour`;
   no walking preference → `default_mobility`. The results page says which defaults were used.
4. **Results**: verdict, comparison card (cheapest nightly price vs best total), top 5 with cost
   breakdown and cash-only total, one map (switch: coloured by total trip cost or by nightly price; two side-by-side maps until 2026-12-10), day-by-day plan, "How this is calculated" expander
   (formulas and parameters are read live from `config.yaml`).

**Maps**: listings coloured in 5 equal-count groups (quintiles of all candidates) on one blue scale,
light = cheaper. Left map: nightly price. Right map: total trip cost. For speed, at most 2,000 listings are
drawn (fixed random sample, seed 42); the two compared listings are always drawn, with a dark ring.
Base map: OpenStreetMap tiles (no API key).

**Warnings always visible**: straight-line approximation; fees not confirmed to be included; any config value marked
`TO_VERIFY` (none at the moment).

## LLM layer (`src/explain.py`, `src/dialogue.py`; brief section 6)

Optional. Used only when the chosen provider's key is set; settings in `config.yaml` → `llm`.
- **Provider `gemini` (default since 2026-12-10, Lucas's choice: free tier):** key `GEMINI_API_KEY`,
  package `google-genai`, model `gemini-3.5-flash-lite` (stable and on the free tier per
  aistudio.google.com/docs/pricing, read 2026-12-10), JSON output via `response_json_schema`, 30 s timeout.
  On the free tier Google may use the requests to improve its products: the app sends only the results
  JSON below (prices, times, neighbourhoods, listing names), no personal data. Free-tier rate limits
  apply; a call that is refused falls back to the templates.
- **Provider `anthropic`:** key `ANTHROPIC_API_KEY`, model `claude-opus-5-5`, effort `low`, 30 s
  timeout, refusal fallback `fallbacks: "default"`.
It never computes anything: every number comes from the engine.

1. **"Why" paragraphs.** `results_payload()` builds a small JSON of the top 5 (each listing's costs,
   hours, transit trips and differences vs. the cheapest listing). The **template** paragraph is built
   from that JSON with fixed sentences. With a key, the LLM receives only that JSON and rewrites the
   paragraphs (structured JSON output).
2. **Number check.** Every number in the LLM's text (regex `\d{1,3}(,\d{3})+(\.\d+)?|\d+(\.\d+)?`) must
   equal some number in the JSON, at the precision written (so 56.60 may be written 57 or 56.6).
   Differences may be written without their minus sign ("€56.60 less"). Digits inside listing
   names count as allowed. A paragraph that fails is replaced by its template; the app says how many.
3. **Fallback.** No key, network error, timeout, refusal or invalid output → all templates. The
   results page always says which text it shows (🤖 Gemini or Claude / 📝 template).
4. **Typed answers.** Each follow-up question also accepts free text. The LLM (if available) must pick one
   of the button labels or "unclear"; otherwise keyword rules decide (`KEYWORDS` in `dialogue.py`;
   for the value-of-time question the first number is snapped to the nearest option: €0/5/10/20,
   lower on a tie). If neither matches, the user is asked to click a button. Answers never create
   values outside the allowed options.

Limitation of the check: it proves a number *exists* in the results, not that it is used for the
right thing (e.g. a listing's 3 transit trips quoted as "3 hours"). The template is always correct.

## Persona experiment (`src/experiment.py`; brief section 8)

**Five simulated profiles, not real users.** Their budgets, nights, interests and walking preference
are assumptions proposed by Claude (listed in `PERSONAS`). For each, the value of time is swept from €0 to €30/hour.

- The engine runs once per persona with value of time 0. Cash cost and travel hours do not depend
  on the value of time, so for any value v: `total = cash_cost + travel_hours × v × guests` (the
  same formula as the engine; `tests/test_experiment.py` checks it picks the same listings).
- "Pricier wins" = the best total-cost listing has a higher nightly price than the cheapest.
- **Break-even value of time** = the lowest v (searched in €0.10 steps) where the pricier stay wins.

Results (`outputs/persona_results.csv`, chart `outputs/persona_breakeven.png`):

| Persona | Break-even (€/h per person) |
|---|---|
| 4 friends, 3 nights, nightlife | 7.2 |
| Older couple, 5 nights, culture | 9.6 |
| Couple, 4 nights, mid budget | 10.5 |
| Family of 4, 5 nights, minimise walking | 16.1 |
| Solo backpacker, 3 nights | 24.7 |

(Since the free-day fix of 2026-12-04. Before it, the family and older couple never switched up to
€30/h and the couple's break-even was €16.4/h.)

At €0/h the cheapest stay wins for every persona. Re-run the script after any change to
`config.yaml` or the data; these numbers will change.

Other outputs: `outputs/worked_examples.md` (the same couple at €20/h, where the pricier stay wins,
and at €10/h, where the cheaper stay wins; each with a hand check), `outputs/screenshots.md` (screenshot list and demo script),
`outputs/persona_sweep.csv` (every €1 step).

## Assumptions register

**Who decided:** "Lucas" = chosen by the project owner. "Claude" = proposed by Claude (AI) from the
data or the literature, then reviewed and accepted by Lucas on 2026-12-02. No value comes from a
team vote or a survey. Values checked against evidence were all kept, so the results did not change.

| Parameter (`config.yaml`) | Value | Who | Type / evidence |
|---|---|---|---|
| `cleaning.price_min_eur` / `price_max_eur` | 20 / 1000 | Claude | Assumption (≈ p0.1 / p99 of raw prices) |
| `cleaning.municipalities` | Lisboa | Lucas | Decision 2026-11-24 (metro area up to ~50 km away) |
| `cleaning.max_quote_nights` | 27 | Claude | Found in the data: 28+ night quotes carry the monthly discount |
| `cleaning.exclude_room_types` | Shared room | Lucas | Decision 2026-11-24 (prices are per bed) |
| `cleaning.hostel_property_type_contains` / `hostel_title_words_regex` | "hostel" / hostel, dorm, bunk, beliche | Lucas asked, Claude wrote the rule | Rooms only, never entire homes |
| `model.fare_per_trip_eur` | 1.72 | Lucas | Carris prices table 2026, "Zapping" ([link](https://www.carris.pt/en/discover/prices-table-2026/), accessed 2026-11-24). Card purchase fee not included (TO_VERIFY). Day pass 7.25 not modelled (limitation) |
| `model.premium_window_eur` | 40 | Lucas | From the brief |
| `model.rooms_max_guests` | 2 | Claude | Assumption: groups of 3+ see entire homes only (room prices may cover one room) |
| `model.default_value_of_time_eur_per_hour` | 10 | Lucas | Assumption from the brief, per person; the persona sweep tests 0–30 |
| `model.detour_factor` | 1.3 | Claude | Literature: average walking route under 1.18 × the straight line in Manhattan, Chicago and Detroit, 1.4 × in suburbs (Boeing 2019, arXiv:1708.00836) |
| `model.walk_speed_kmh` | 4.0 | Claude | Literature: usual outdoor pace 1.31 m/s = 4.7 km/h (Murtagh et al. 2021, *Sports Medicine*); ~15% lower for hills |
| `model.transit_speed_kmh` | 15 | Claude | Evidence: Carris buses 13.66 km/h, trams 7.44 km/h in 2025 (Renascença, 22 Dec 2025); metro faster, no official figure found |
| `model.transit_wait_min` | 8 | Claude | Pure assumption (wait + walk to the stop, per transit leg) |
| `model.max_walk_km` | walk_ok 1.5 / minimise_walking 0.6 | Claude | Pure assumption (~23 min / ~9 min walk) |
| `model.default_mobility` | walk_ok | Claude | Assumption (used until R3 is answered) |
| `itinerary.max_sights_per_day` | 6 | Lucas | From the brief |
| `itinerary.max_day_radius_km` | 2.0 | Claude | From our sights: compact days ≤ ~1 km across, mixed days 2.8–6.6 km |
| `itinerary.free_day_trips` / `free_day_destination` | true / Praça do Comércio | Claude, accepted by Lucas 2026-12-04 | Assumption: N nights = N days out; each day without sights = one round trip to the centre |
| `visit_minutes` in sights.csv | per row | Claude | Assumption (shown in the plan, not costed) |
| Persona budgets, nights, interests, walking (`src/experiment.py`) | per persona | Claude | Simulated profiles, not survey data |

Sources (each opened and its figure checked on 2026-12-02): Murtagh et al. (2021) "Outdoor Walking Speeds of
Apparently Healthy Adults: A Systematic Review and Meta-analysis", *Sports Medicine* (https://pubmed.ncbi.nlm.nih.gov/33030707/);
Boeing (2019) "The Morphology and Circuity of Walkable and Drivable Street Networks", in L. D'Acci (ed.),
*The Mathematics of Urban Morphology*, Birkhäuser (https://arxiv.org/abs/1708.00836); Renascença, "Autocarros da
Carris: velocidade média atinge valor mais baixo de sempre", 22 Dec 2025, citing Carris's *Plano de Atividades e
Orçamento 2026* (https://rr.pt/noticia/pais/2025/12/22/autocarros-da-carris-velocidade-media-atinge-valor-mais-baixo-de-sempre/452695/).

## Known limitations
- Straight-line distance ignores hills and the real transit network.
- Not confirmed whether `price` includes Airbnb's service and cleaning fees; one quote date, no seasonality.
- Groups of 3+ guests see only entire homes (`model.rooms_max_guests` = 2): a room's price may cover one room even when `accommodates` counts several. This also drops genuine quadruple rooms.
- Single-trip fare per leg; a day pass would cap transport cost for transit-heavy days.
- Snapshot data, not live availability.
