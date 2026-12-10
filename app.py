"""Airbnb Total Trip Cost: Lisbon prototype (Milestones M3 + M4).

Run from the project root:   streamlit run app.py

Three screens, kept in st.session_state["stage"]:
    "form"      -> the inputs (brief, section 3)
    "questions" -> up to 3 rule-based follow-up questions (src/dialogue.py); typed answers are
                   mapped to the allowed options by the LLM (Gemini or Claude, if its key is set) or keywords
    "results"   -> ranking, "why" paragraphs (src/explain.py: template, or LLM + number check),
                   comparison card, verdict, map, day plan, assumptions
Every number shown comes from src/recommend.py (formulas in README.md, values in config.yaml).
"""
import json
import math

import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from src.dialogue import (TAG_LABELS, apply_answer, available_tags, next_question, parse_free_text,
                          sights_for_tags)
from src.explain import explain, key_env, llm_available, llm_name, results_payload
from src.itinerary import spread_km
from src.maps import build_map
from src.recommend import TripInputs, load_config, load_listings, load_sights, recommend, vot_text

st.set_page_config(page_title="Total Trip Cost · Lisbon", page_icon="🧳", layout="wide")

MOBILITY_LABELS = {"walk_ok": "Walking is fine", "minimise_walking": "Minimise walking"}


# ---------------------------------------------------------------- data (cached: loaded once)
@st.cache_data
def get_config():
    return load_config()


@st.cache_data
def get_listings():
    return load_listings(get_config())


@st.cache_data
def get_sights():
    return load_sights(get_config())


@st.cache_data(show_spinner="Calculating the total trip cost for every listing…")
def run_engine(budget, nights, guests, premium, sight_ids, vot, mobility, room_type, separate):
    # Plain arguments (not a TripInputs object) so Streamlit can cache by value.
    inp = TripInputs(stay_budget_eur=budget, nights=nights, guests=guests, premium_window_eur=premium,
                     sight_ids=list(sight_ids), value_of_time_eur_per_hour=vot, mobility=mobility,
                     room_type=room_type, need_separate_bedrooms=separate)
    return recommend(inp, get_config(), get_listings(), get_sights())


@st.cache_data(show_spinner="Writing the explanations…")
def get_explanation(payload_json: str):
    # Cached by the payload text, so the LLM is called once per distinct result, not on every rerun.
    return explain(json.loads(payload_json), get_config())


def to_verify_values(node, path=""):
    """Every config value still marked TO_VERIFY (brief: none may be shown without a warning)."""
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in to_verify_values(v, f"{path}{k}.")]
    return [path.rstrip(".")] if node == "TO_VERIFY" else []


def eur(x, decimals=2):
    return f"€{x:,.{decimals}f}"


cfg, listings, sights = get_config(), get_listings(), get_sights()
sight_name = dict(zip(sights["sight_id"], sights["name"]))
ss = st.session_state
ss.setdefault("stage", "form")

st.title("🧳 Total Trip Cost · Lisbon")
st.caption("Ranks Airbnb listings by what the whole trip costs you (stay + transport + your time), "
           "not by nightly price alone. Prototype for a course project, not an Airbnb product.")


# ---------------------------------------------------------------- stage 1: inputs form
def show_form():
    with st.form("inputs"):
        c1, c2, c3 = st.columns(3)
        nights = c1.number_input("Nights", 1, 14, 4)
        guests = c2.number_input("Guests", 1, 8, 2)
        budget = c3.number_input("Stay budget, total for all nights (€)", min_value=1.0, value=None,
                                 step=50.0, placeholder="required, e.g. 600")
        premium = st.slider("How much above your budget would you go for a better location? (€)",
                            0, 100, int(cfg["model"]["premium_window_eur"]))

        tags = st.multiselect("Interests (picks all sights with that tag)", available_tags(sights),
                              format_func=TAG_LABELS.get)
        chosen = st.multiselect("…or pick the sights you want to see", sights["sight_id"].tolist(),
                                format_func=sight_name.get)

        c4, c5, c6 = st.columns(3)
        default_vot = cfg["model"]["default_value_of_time_eur_per_hour"]
        vot = c4.number_input("Value of your time (€ per hour, per person)", 0.0, 50.0, value=None,
                              step=1.0, placeholder=f"default €{default_vot} (assumption)")
        mobility = c5.radio("Walking", list(MOBILITY_LABELS), index=None,
                            format_func=MOBILITY_LABELS.get)
        room_options = ["Any"] + sorted(listings["room_type"].unique())
        room = c6.selectbox("Room type", room_options)

        if st.form_submit_button("Find my best stay", type="primary"):
            if budget is None:
                st.error("Please enter your stay budget.")
                return
            # Chosen sights win; otherwise the interest tags preselect sights.
            sight_ids = chosen or (sights_for_tags(sights, tags) if tags else [])
            ss.state = {"nights": int(nights), "guests": int(guests), "budget": float(budget),
                        "premium": float(premium), "sight_ids": sight_ids, "value_of_time": vot,
                        "mobility": mobility, "room_type": None if room == "Any" else room,
                        "need_separate_bedrooms": None}
            ss.answers = []  # (question, answer label) for the summary
            ss.stage = "questions"
            st.rerun()


# ---------------------------------------------------------------- stage 2: follow-up questions
def show_questions():
    q = next_question(ss.state, len(ss.answers), sights)
    if q is None:
        ss.stage = "results"
        st.rerun()
    st.subheader(f"Quick question {len(ss.answers) + 1}")
    st.write(q.text)
    cols = st.columns(len(q.options))
    for col, (label, value) in zip(cols, q.options):
        if col.button(label, key=f"{q.rule}-{label}", width="stretch"):
            ss.state = apply_answer(ss.state, q.rule, value, sights)
            ss.answers.append((q.text, label))
            st.rerun()
    # Free-text answer (brief, section 6b): mapped to one of the buttons above, never to a new value.
    with st.form(f"typed-{q.rule}", clear_on_submit=True):
        typed = st.text_input("…or answer in your own words", placeholder="e.g. " + {
            "R1": "I love museums", "R2": "maybe 15 euros", "R3": "my knees hurt",
            "R4": "yes, two bedrooms"}[q.rule])
        if st.form_submit_button("Send") and typed.strip():
            value, how = parse_free_text(q, typed, cfg)
            if value is None:
                st.warning("Sorry, I couldn't match that to one of the options. Please click a button.")
            else:
                label = {v: l for l, v in q.options}[value]
                ss.state = apply_answer(ss.state, q.rule, value, sights)
                ss.answers.append((q.text, f"{label} (you typed “{typed.strip()}”; "
                                           f"matched by {llm_name(cfg) if how == 'llm' else 'keywords'})"))
                st.rerun()
    st.write("")
    if st.button("Skip, show results"):
        ss.stage = "results"
        st.rerun()


# ---------------------------------------------------------------- stage 3: results
def show_results():
    s, m = ss.state, cfg["model"]
    notes = []  # defaults we had to fill in, shown to the user
    sight_ids = s["sight_ids"]
    if not sight_ids:
        sight_ids = sights["sight_id"].tolist()
        notes.append(f"No sights chosen, so all {len(sight_ids)} sights are used.")
    vot = s["value_of_time"]
    if vot is None:
        vot = float(m["default_value_of_time_eur_per_hour"])
        notes.append(f"Value of time not given, so the default €{vot:.0f}/hour per person is used "
                     "(an assumption).")
    mobility = s["mobility"]
    if mobility is None:
        mobility = m["default_mobility"]
        notes.append(f"Walking preference not given, so '{MOBILITY_LABELS[mobility]}' is used.")

    res = run_engine(s["budget"], s["nights"], s["guests"], s["premium"], tuple(sight_ids), vot,
                     mobility, s["room_type"], s["need_separate_bedrooms"])

    if st.button("← Start over"):
        ss.stage = "form"
        st.rerun()

    # Warnings that must always be visible.
    missing = to_verify_values(cfg) + ([] if m.get("fare_is_verified") else ["model.fare_per_trip_eur"])
    if missing:
        st.warning("⚠️ Some values are not verified yet (TO_VERIFY): " + ", ".join(missing))
    st.info("Distances are **straight-line approximations** (× detour factor), not real routes. "
            "Nightly prices come from Inside Airbnb. **We could not confirm whether Airbnb's fees are "
            "included**: the price quotes list no service fee and almost never a cleaning fee, so the "
            "amount paid at checkout may be higher.")

    summary = (f"**Your trip:** {s['nights']} nights · {s['guests']} guest(s) · budget {eur(s['budget'], 0)} "
               f"(+{eur(s['premium'], 0)} for a better location) · {len(sight_ids)} sights · value of time "
               f"€{vot_text(vot)}/h per person · {MOBILITY_LABELS[mobility]}")
    if s["room_type"]:
        summary += f" · {s['room_type']}"
    if s["need_separate_bedrooms"]:
        summary += " · separate bedrooms (whole place, 2+ bedrooms)"
    st.markdown(summary)
    for q, a in ss.answers:
        st.caption(f"You answered: {q} → **{a}**")
    for n in notes:
        st.caption("ℹ️ " + n)

    if not res["ok"]:
        st.error(res["message"])
        return

    best, cheap, diff = res["best"], res["cheapest"], res["comparison"]
    st.caption(f"{res['n_candidates']:,} listings fit your group and budget.")

    # ---- verdict + comparison card
    st.header("Verdict")
    box = st.success if res["verdict"]["winner"] == "pricier" else st.info
    box(res["verdict"]["text"])

    rows = [("Nightly price", "price"), ("Stay", "stay_cost"), ("Transport (fares)", "transport_cost"),
            ("Your time (valued)", "time_cost"), ("Cash you pay (stay + transport)", "cash_cost"),
            ("Total trip cost", "total_cost")]

    def card(left, right, d, left_title, right_title, diff_title):
        """Two listings side by side with the difference (right − left), every row from the engine."""
        return pd.DataFrame({
            "": [r[0] for r in rows] + ["Travel time (hours)", "Transit trips"],
            left_title: [eur(left[k]) for _, k in rows] + [f"{left['travel_hours']:.2f}",
                                                          f"{left['transit_legs']:.0f}"],
            right_title: [eur(right[k]) for _, k in rows] + [f"{right['travel_hours']:.2f}",
                                                            f"{right['transit_legs']:.0f}"],
            diff_title: [f"{d[k]:+,.2f} €" for _, k in rows] +
                        [f"{d['travel_hours']:+.2f}", f"{d['transit_legs']:+.0f}"],
        })

    def link(label, row):
        return (f"**{label}:** [{row['name']}]({row['listing_url']}) · "
                f"{row['neighbourhood_cleansed']} · {row['room_type']}")

    if not res["cheapest_is_best"]:
        st.subheader("Cheapest nightly price vs. best total trip cost")
        st.dataframe(card(cheap, best, diff, "Cheapest per night", "Best total cost",
                          "Difference (best − cheapest)"), hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        c1.markdown(link("Cheapest per night", cheap))
        c2.markdown(link("Best total cost", best))
    else:
        # The cheapest IS the best: compare it with the closest pricier stay, never with itself.
        alt, be = res["alternative"], res["break_even"]
        if alt is None:
            st.subheader("Your best stay (also the cheapest)")
            st.caption("No listing with a higher nightly price fits your group and budget, "
                       "so there is no alternative to compare with.")
            one = card(best, best, {k: 0.0 for k in diff}, "Your best stay", "_", "__")
            st.dataframe(one[["", "Your best stay"]], hide_index=True, width="stretch")
            st.markdown(link("Your best stay", best))
        else:
            st.subheader("Your best stay (also the cheapest) vs. the closest alternative")
            st.dataframe(card(best, alt, res["alternative_comparison"],
                              "Your best (cheapest)", "Closest alternative",
                              "Difference (alternative − best)"), hide_index=True, width="stretch")
            c1, c2 = st.columns(2)
            c1.markdown(link("Your best (cheapest)", best))
            c2.markdown(link("Closest alternative", alt))
            st.caption("Closest alternative = the stay with the lowest total trip cost among those "
                       "with a higher nightly price.")
        if be["status"] == "ok":
            # Rounded UP to the cent, so at the value shown a pricier stay really does win.
            v = math.ceil(be["value_of_time"] * 100 - 1e-9) / 100
            if v <= 50:
                st.info(f"ℹ️ A pricier, better-located stay would beat this one if your time were "
                        f"worth **€{v:,.2f}/hour per person or more** (you entered €{vot_text(vot)}).")
            else:
                st.info(f"ℹ️ A pricier stay would only beat this one above €{v:,.2f}/hour per person, "
                        "more than the app's maximum of €50.")
        elif be["status"] == "none_faster":
            st.info("ℹ️ No pricier stay saves you travel time, so this one wins at any value of time.")

    # ---- top 5
    st.header("Top 5 by total trip cost")
    top = res["top5"].copy()
    top.insert(0, "Rank", range(1, len(top) + 1))
    top["Budget"] = top["over_budget"].map(
        lambda o: f"over budget (within +€{s['premium']:.0f})" if o else "within budget")
    st.dataframe(
        top[["Rank", "listing_url", "name", "neighbourhood_cleansed", "room_type", "price", "stay_cost",
             "transport_cost", "time_cost", "total_cost", "cash_cost", "travel_hours", "Budget"]],
        hide_index=True, width="stretch",
        column_config={
            "listing_url": st.column_config.LinkColumn("Listing", display_text="open"),
            "name": "Name", "neighbourhood_cleansed": "Neighbourhood", "room_type": "Room type",
            "price": st.column_config.NumberColumn("€/night", format="€%.2f"),
            "stay_cost": st.column_config.NumberColumn("Stay", format="€%.2f"),
            "transport_cost": st.column_config.NumberColumn("Transport", format="€%.2f"),
            "time_cost": st.column_config.NumberColumn("Time (valued)", format="€%.2f"),
            "total_cost": st.column_config.NumberColumn("Total", format="€%.2f"),
            "cash_cost": st.column_config.NumberColumn("Cash only", format="€%.2f"),
            "travel_hours": st.column_config.NumberColumn("Travel h", format="%.1f"),
        })
    st.caption("Total = stay + transport + time. 'Cash only' = stay + transport: time is not money you pay.")

    # ---- why each listing ranks where it does (template, or the LLM with a number check)
    st.subheader("Why these listings?")
    payload = results_payload(res)
    why = get_explanation(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    for r in payload["results"]:
        st.markdown(f"**{r['rank']}. {r['name']}** · {r['neighbourhood']}")
        st.write(why["texts"][r["rank"]])
    used_claude = "llm" in why["source"].values()
    st.caption(("🤖 " if used_claude else "📝 ") + why["note"])

    # ---- one map, coloured by total trip cost by default; the switch shows nightly price instead
    # (Lucas, 2026-12-10: one map instead of two side by side, same listings and numbers).
    st.header("Where the good deals are")
    chosen_sights = sights[sights["sight_id"].isin(sight_ids)]
    metric = st.radio("Colour the listings by", ["total_cost", "price"], horizontal=True,
                      format_func={"total_cost": "Total trip cost for you (€)",
                                   "price": "Nightly price (€/night)"}.get, key="map_metric")
    fmap, legend = build_map(res["ranked"], metric, chosen_sights, best["id"], cheap["id"], s["nights"])
    st_folium(fmap, height=480, use_container_width=True, returned_objects=[], key=f"map-{metric}")
    st.markdown(" ".join(
        f"<span style='display:inline-block;width:12px;height:12px;background:{c};"
        f"border-radius:2px;margin:0 4px 0 10px;vertical-align:middle'></span>{t}"
        for c, t in legend), unsafe_allow_html=True)
    st.caption("Light = cheaper, dark = more expensive (5 equal-count groups of all candidate listings). "
               "Switch the colouring to see listings that look expensive per night become cheap once "
               "transport and time are counted. Large ringed dots = the best total and the cheapest "
               "nightly listing (one dot when they are the same listing). ★ = your sights. "
               "Up to 2,000 listings are drawn for speed.")

    # ---- day-by-day plan
    st.header("Day-by-day plan for the best listing")
    st.caption("Sights are grouped into days by area (same days for every listing); "
               "each day is ordered for the least travel time from and back to the listing. "
               "A stay of N nights has N days out: days without planned sights count one round trip "
               "to the city centre (Praça do Comércio).")
    limit = cfg["itinerary"]["max_day_radius_km"]
    if any(spread_km(d) > limit for d in res["days"]):
        st.caption(f"ℹ️ Some days cover more than one area: with {len(sight_ids)} sights, "
                   f"{s['nights']} nights and at most {cfg['itinerary']['max_sights_per_day']} sights "
                   "a day, they cannot all be kept together. More nights or fewer sights fixes this.")
    for day in res["plan"]:
        visit = sum(x["visit_minutes"] for x in day["stops"])
        travel = sum(l["hours"] for l in day["legs"]) * 60
        with st.expander(f"Day {day['day']}: " + " → ".join(x["name"] for x in day["stops"]),
                         expanded=day["day"] == 1):
            st.caption(f"Travel ≈ {travel:.0f} min · visiting ≈ {visit} min (visit times are assumptions)")
            legs = pd.DataFrame([{
                "From": l["from"], "To": l["to"], "Mode": l["mode"],
                "Distance (km)": round(l["distance_km"], 2), "Time (min)": round(l["hours"] * 60),
                "Fare per person (€)": l["fare_per_person_eur"],
            } for l in day["legs"]])
            st.dataframe(legs, hide_index=True, width="stretch")

    # ---- assumptions
    p = res["params"]
    with st.expander("How this is calculated"):
        st.markdown(f"""
**Formulas** (full version in README.md)

- A listing is a candidate if it sleeps at least {s['guests']} and `nightly price × {s['nights']} ≤ budget + premium window` (€{s['budget'] + s['premium']:,.0f}), and the host allows a {s['nights']}-night stay (minimum and maximum nights). Groups of more than {cfg['model']['rooms_max_guests']} guests see only entire homes, because a room's price may cover a single room (assumption).
- Distance of a leg = straight-line distance × **{p.detour_factor}** (detour factor).
- A leg is **walked** if its distance ≤ **{p.max_walk_km} km** ({MOBILITY_LABELS[mobility]}): time = distance ÷ **{p.walk_speed_kmh} km/h**, fare €0.
- Otherwise it is **public transport**: time = distance ÷ **{p.transit_speed_kmh} km/h** + **{p.transit_wait_min} min** waiting, fare **€{p.fare_per_trip_eur}** per person.
- Days out = {s['nights']} (one per night). Days without planned sights count **one round trip to the city centre** (Praça do Comércio), because guests go out every day (assumption).
- `stay = nightly price × nights`
- `transport = number of transit trips × €{p.fare_per_trip_eur} × {s['guests']} guests`
- `time = travel hours × €{vot_text(vot)}/h × {s['guests']} guests`
- `total = stay + transport + time` (used for the ranking) · `cash = stay + transport`
- Sight tickets are not included: they cost the same whichever listing you choose.

**Assumptions (proposed by Claude and checked against published evidence where it exists; none measured for Lisbon):** detour factor {p.detour_factor}, walking speed {p.walk_speed_kmh} km/h, transit speed {p.transit_speed_kmh} km/h, waiting time {p.transit_wait_min} min, walking limits {m['max_walk_km']['walk_ok']} km (walking fine) / {m['max_walk_km']['minimise_walking']} km (minimise walking), default value of time €{m['default_value_of_time_eur_per_hour']}/h, one round trip to the city centre on each day without planned sights, visit times per sight, price range €{cfg['cleaning']['price_min_eur']}–{cfg['cleaning']['price_max_eur']}/night kept.

**Sourced values:** fare €{p.fare_per_trip_eur} = Carris "Zapping" single trip, [prices table 2026](https://www.carris.pt/en/discover/prices-table-2026/) (accessed 2026-11-24). Listings: [Inside Airbnb](https://insideairbnb.com/get-the-data/) Lisbon snapshot {cfg['data']['snapshot_date']} (CC BY 4.0), city of Lisboa only, shared rooms and month-long price quotes excluded. Sight coordinates: OpenStreetMap.

**Explanations:** the "why" paragraphs are template text built from the numbers above. If an API key is set, {llm_name(cfg)} ({cfg['llm']['gemini_model'] if cfg['llm']['provider'] == 'gemini' else cfg['llm']['model']}) rewords them; it sees only the results and every number it writes is checked against them, otherwise the template is shown. {llm_name(cfg)} is {'ON' if llm_available(cfg) else f'OFF (no {key_env(cfg)})'} for this session.

**Limitations:** straight lines ignore hills and the real transit network · it is not confirmed whether prices include Airbnb's service and cleaning fees (checkout may cost more), and prices are a single quote date (no seasons) · a day pass (€7.25) could make transit-heavy days cheaper · snapshot data, not live availability.
""")


{"form": show_form, "questions": show_questions, "results": show_results}[ss.stage]()
