"""Persona experiment (brief, section 8, Milestone M5). Run from the project root:

    python -m src.experiment

SIMULATED PROFILES, NOT REAL USERS. Five made-up travellers; their budgets, nights and interests
are assumptions proposed by Claude, chosen to cover different situations, not survey data.

For each persona we sweep the value of time from 0 to 30 EUR/hour and record whether the best
total-cost listing has a higher nightly price than the cheapest listing, and the BREAK-EVEN value
of time: the lowest value at which the pricier stay starts winning.

Why the sweep is cheap: cash cost (stay + transport) and travel hours do not depend on the value
of time, so we run the engine ONCE per persona (value of time = 0) and then, for any value v,
    total = cash_cost + travel_hours * v * guests        (same formula as cost_model.py)
for every listing at once. tests/test_experiment.py checks this against the full engine.

Outputs (outputs/):
    persona_results.csv    one row per persona (summary + break-even)
    persona_sweep.csv      one row per persona per EUR 1/hour step (0..30)
    persona_breakeven.png  chart for the report
"""
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")  # write files, no window
import matplotlib.pyplot as plt  # noqa: E402

from src.dialogue import sights_for_tags  # noqa: E402
from src.recommend import TripInputs, load_config, load_listings, load_sights, recommend  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"

VOT_MAX = 30.0           # brief: sweep 0-30 EUR/hour
FINE_STEP = 0.10         # grid used to find the break-even (precision of the reported value)
REPORT_STEP = 1.0        # grid written to persona_sweep.csv
LABEL = "simulated profile (not a real user)"


@dataclass
class Persona:
    key: str
    description: str
    nights: int
    guests: int
    stay_budget_eur: float   # ASSUMPTION (proposed by Claude), total for the stay
    tags: list[str]          # interests -> all sights with these tags (data/sights.csv)
    mobility: str


# All values below are ASSUMPTIONS made up to cover different situations (brief, section 8).
PERSONAS = [
    Persona("backpacker", "Solo backpacker, 3 nights, low budget", 3, 1, 210,
            ["viewpoints", "nightlife"], "walk_ok"),
    Persona("couple", "Couple city break, 4 nights, mid budget", 4, 2, 600,
            ["culture", "viewpoints"], "walk_ok"),
    Persona("family", "Family of 4, 5 nights, minimise walking", 5, 4, 1250,
            ["culture", "beaches_river"], "minimise_walking"),
    Persona("friends", "4 friends, 3 nights, nightlife", 3, 4, 750,
            ["nightlife", "viewpoints"], "walk_ok"),
    Persona("older_couple", "Older couple, 5 nights, culture, minimise walking", 5, 2, 900,
            ["culture"], "minimise_walking"),
]


def persona_inputs(p: Persona, sights: pd.DataFrame, vot: float = 0.0) -> TripInputs:
    return TripInputs(stay_budget_eur=p.stay_budget_eur, nights=p.nights, guests=p.guests,
                      sight_ids=sights_for_tags(sights, p.tags), value_of_time_eur_per_hour=vot,
                      mobility=p.mobility)


def best_and_cheapest(ranked: pd.DataFrame, guests: int, vot: float) -> tuple[int, int]:
    """Row positions of (best total, cheapest per night) at value of time `vot`, using the same
    tie-breaks as recommend.py: best = lowest total then id; cheapest = lowest price, total, id."""
    total = ranked["cash_cost"].to_numpy() + ranked["travel_hours"].to_numpy() * vot * guests
    ids = ranked["id"].to_numpy()
    best = np.lexsort((ids, total))[0]
    price = ranked["price"].to_numpy()
    cheapest = np.lexsort((ids, total, price))[0]
    return int(best), int(cheapest)


def sweep(ranked: pd.DataFrame, guests: int, step: float) -> pd.DataFrame:
    rows = []
    for vot in np.round(np.arange(0, VOT_MAX + step / 2, step), 2):
        b, c = best_and_cheapest(ranked, guests, vot)
        B, C = ranked.iloc[b], ranked.iloc[c]
        total_b = B["cash_cost"] + B["travel_hours"] * vot * guests
        total_c = C["cash_cost"] + C["travel_hours"] * vot * guests
        rows.append({
            "value_of_time_eur_per_hour": vot,
            "best_id": B["id"], "best_price": B["price"], "best_neighbourhood": B["neighbourhood_cleansed"],
            "cheapest_id": C["id"], "cheapest_price": C["price"],
            "best_is_pricier": bool(B["price"] > C["price"]),
            "extra_price_per_night": B["price"] - C["price"],
            "extra_cash_eur": B["cash_cost"] - C["cash_cost"],
            "hours_saved": C["travel_hours"] - B["travel_hours"],
            "total_saving_eur": total_c - total_b,
        })
    return pd.DataFrame(rows)


def run_persona(p: Persona, cfg, listings, sights) -> tuple[dict, pd.DataFrame]:
    res = recommend(persona_inputs(p, sights), cfg, listings, sights)
    if not res["ok"]:
        raise RuntimeError(f"{p.key}: {res['message']}")
    ranked = res["ranked"]
    fine = sweep(ranked, p.guests, FINE_STEP)
    coarse = sweep(ranked, p.guests, REPORT_STEP)

    pricier = fine[fine["best_is_pricier"]]
    be = pricier.iloc[0] if len(pricier) else None
    at = {v: bool(fine.loc[np.isclose(fine["value_of_time_eur_per_hour"], v), "best_is_pricier"].iloc[0])
          for v in (0, 10, 20, 30)}
    summary = {
        "persona": p.key, "description": p.description, "profile_type": LABEL,
        "nights": p.nights, "guests": p.guests, "stay_budget_eur": p.stay_budget_eur,
        "interests": "+".join(p.tags), "mobility": p.mobility,
        "n_sights": len(persona_inputs(p, sights).sight_ids), "n_days": len(res["days"]),
        "n_candidate_listings": len(ranked),
        "cheapest_price_per_night": ranked["price"].min(),
        **{f"pricier_wins_at_{v}": at[v] for v in at},
        "share_of_sweep_pricier_wins": round(fine["best_is_pricier"].mean(), 3),
        "break_even_vot_eur_per_hour": None if be is None else be["value_of_time_eur_per_hour"],
        "at_break_even_extra_price_per_night": None if be is None else round(be["extra_price_per_night"], 2),
        "at_break_even_extra_cash_eur": None if be is None else round(be["extra_cash_eur"], 2),
        "at_break_even_hours_saved": None if be is None else round(be["hours_saved"], 2),
    }
    coarse.insert(0, "persona", p.key)
    fine.insert(0, "persona", p.key)
    return summary, coarse, fine


def chart(summary: pd.DataFrame, sweeps: pd.DataFrame, path: Path):
    """Small multiples (one panel per persona, same axes): extra nightly price of the
    best-total listing vs the cheapest one. 0 = the cheapest stay wins."""
    ink, muted, grid, line = "#0b0b0b", "#898781", "#e1e0d9", "#2a78d6"
    n = len(summary)
    fig, axes = plt.subplots(1, n, figsize=(3.0 * n, 3.2), sharey=True, facecolor="#fcfcfb")
    ymax = max(5, sweeps["extra_price_per_night"].max() * 1.15)
    for ax, (_, s) in zip(axes, summary.iterrows()):
        d = sweeps[sweeps["persona"] == s["persona"]]
        ax.set_facecolor("#fcfcfb")
        ax.step(d["value_of_time_eur_per_hour"], d["extra_price_per_night"], where="post",
                color=line, linewidth=2)
        be = s["break_even_vot_eur_per_hour"]
        # The break-even value goes in the title (it can never overlap the line there);
        # the dashed line marks where it is.
        if pd.notna(be):
            ax.axvline(be, color=muted, linestyle="--", linewidth=1)
            result = f"break-even: €{be:.1f}/h"
        else:
            result = "cheapest stay wins up to €30/h"
        ax.set_title(s["description"].replace(", ", "\n", 1) + "\n" + result, fontsize=8.5, color=ink)
        ax.set_xlim(0, VOT_MAX)
        ax.set_ylim(-0.5, ymax)
        ax.set_xlabel("value of time (€/hour per person)", fontsize=8, color=muted)
        ax.grid(axis="y", color=grid, linewidth=0.6)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color("#c3c2b7")
        ax.tick_params(colors=muted, labelsize=8)
    axes[0].set_ylabel("extra €/night of the best-total listing\nvs the cheapest (0 = cheapest wins)",
                       fontsize=8, color=muted)
    fig.suptitle("When does a pricier, better-located stay win? (simulated profiles, not real users)",
                 fontsize=10, color=ink)
    fig.tight_layout()
    fig.savefig(path, dpi=200, facecolor=fig.get_facecolor())
    plt.close(fig)


# ---------------------------------------------------------------- worked examples for the report
def _hand_check(row, plan, inp, p) -> list[str]:
    """Rebuild one listing's total from its day plan + config only (no engine numbers)."""
    legs = [leg for day in plan for leg in day["legs"]]
    hours = sum(leg["hours"] for leg in legs)
    n_transit = sum(leg["mode"] == "transit" for leg in legs)
    stay = row["price"] * inp.nights
    transport = n_transit * p.fare_per_trip_eur * inp.guests
    time_cost = hours * inp.value_of_time_eur_per_hour * inp.guests
    total = stay + transport + time_cost
    assert abs(total - row["total_cost"]) < 0.01, "hand check does not match the engine"
    return [
        f"- stay = €{row['price']:.2f} × {inp.nights} nights = **€{stay:.2f}**",
        f"- transport = {n_transit} transit legs × €{p.fare_per_trip_eur} × {inp.guests} guests = **€{transport:.2f}**",
        f"- time = {hours:.3f} h × €{inp.value_of_time_eur_per_hour:.0f}/h × {inp.guests} guests = **€{time_cost:.2f}**",
        f"- total = **€{total:.2f}** (engine: €{row['total_cost']:.2f}) · cash only = €{stay + transport:.2f}",
    ]


def worked_example(title: str, persona: Persona, vot: float, cfg, listings, sights) -> str:
    from src.itinerary import plan_for_listing

    inp = persona_inputs(persona, sights, vot)
    res = recommend(inp, cfg, listings, sights)
    b, c, p = res["best"], res["cheapest"], res["params"]
    lines = [
        f"## {title}",
        "",
        f"**Persona, {LABEL}:** {persona.description}. {persona.guests} guest(s), {persona.nights} nights, "
        f"stay budget €{persona.stay_budget_eur:.0f} (+€{inp.premium_window_eur:.0f} premium window), "
        f"interests {', '.join(persona.tags)}, {persona.mobility}, value of time €{vot:.0f}/h per person.",
        "",
        "**To reproduce in the app:** enter nights, guests and budget as above; pick the interests; "
        f"value of time {vot:.0f}; walking = {persona.mobility}.",
        "",
        f"Candidates: {res['n_candidates']:,} listings. Days (same for every listing):",
    ]
    lines += [f"- Day {i}: " + ", ".join(d["name"]) for i, d in enumerate(res["days"], 1)]
    lines += ["", "| | Cheapest per night | Best total cost | Difference |", "|---|---|---|---|"]
    for label, k in [("Nightly price", "price"), ("Stay", "stay_cost"), ("Transport", "transport_cost"),
                     ("Time (valued)", "time_cost"), ("Cash (stay + transport)", "cash_cost"),
                     ("**Total**", "total_cost")]:
        lines.append(f"| {label} | €{c[k]:.2f} | €{b[k]:.2f} | {b[k] - c[k]:+.2f} |")
    lines.append(f"| Travel hours | {c['travel_hours']:.2f} | {b['travel_hours']:.2f} | "
                 f"{b['travel_hours'] - c['travel_hours']:+.2f} |")
    lines.append(f"| Transit trips | {c['transit_legs']} | {b['transit_legs']} | "
                 f"{b['transit_legs'] - c['transit_legs']:+d} |")
    lines += ["",
              f"- Cheapest: [{c['name']}]({c['listing_url']}) · {c['neighbourhood_cleansed']} · {c['room_type']}",
              f"- Best total: [{b['name']}]({b['listing_url']}) · {b['neighbourhood_cleansed']} · {b['room_type']}",
              "", f"**Verdict (as shown in the app):** {res['verdict']['text']}", "",
              "**Hand check, best listing** (from its day plan and config.yaml only):"]
    lines += _hand_check(b, res["plan"], inp, p)
    if b["id"] != c["id"]:
        lines += ["", "**Hand check, cheapest listing:**"]
        lines += _hand_check(c, plan_for_listing(c, res["days"], p), inp, p)
    else:
        # The cheapest listing is also the best: show the runner-up so the reader sees what lost.
        r = res["ranked"].iloc[1]
        lines += ["", f"**Runner-up (rank 2):** [{r['name']}]({r['listing_url']}) · "
                      f"{r['neighbourhood_cleansed']} · €{r['price']:.2f}/night. It saves "
                      f"{c['travel_hours'] - r['travel_hours']:.2f} h of travel (worth "
                      f"€{c['time_cost'] - r['time_cost']:.2f}) but costs €{r['cash_cost'] - c['cash_cost']:.2f} "
                      f"more in cash, so its total is €{r['total_cost'] - c['total_cost']:.2f} higher.", "",
                  "**Hand check, runner-up:**"]
        lines += _hand_check(r, plan_for_listing(r, res["days"], p), inp, p)
    return "\n".join(lines) + "\n"


def write_worked_examples(cfg, listings, sights):
    by_key = {p.key: p for p in PERSONAS}
    default_vot = float(cfg["model"]["default_value_of_time_eur_per_hour"])
    # Same couple, two values of time: the brief's test scenario 2 (couple, value of time EUR 20,
    # central sights: a pricier central stay "should be able to win") against the default.
    # One persona makes the demo a single story, and both listings are private rooms for two,
    # so their prices are comparable (unlike room listings for groups; see rooms_max_guests).
    high_vot = 20.0
    text = ("# Worked examples (generated by `python -m src.experiment`)\n\n"
            "Every number below comes from the engine and is re-computed by hand from the day plan "
            f"and `config.yaml` (the script stops if they disagree). Same couple, value of time "
            f"€{high_vot:.0f}/h (Example A, the brief's test scenario 2) and the default "
            f"€{default_vot:.0f}/h (Example B).\n"
            "Listing data: Inside Airbnb Lisbon snapshot; it is not confirmed whether prices include "
            "Airbnb's service and cleaning fees; distances are straight-line approximations.\n\n")
    text += worked_example("Example A: the pricier, better-located stay wins", by_key["couple"], high_vot,
                           cfg, listings, sights)
    text += "\n" + worked_example("Example B: the cheaper stay wins", by_key["couple"], default_vot,
                                  cfg, listings, sights)
    (OUT / "worked_examples.md").write_text(text, encoding="utf-8")


def main():
    cfg = load_config()
    listings, sights = load_listings(cfg), load_sights(cfg)
    OUT.mkdir(exist_ok=True)
    summaries, sweeps, fines = [], [], []
    for p in PERSONAS:
        s, sw, fine = run_persona(p, cfg, listings, sights)
        summaries.append(s)
        sweeps.append(sw)
        fines.append(fine)
        be = s["break_even_vot_eur_per_hour"]
        print(f"{p.key:13} candidates {s['n_candidate_listings']:5,}  "
              f"pricier wins at 0/10/20/30: {s['pricier_wins_at_0']!s:5} {s['pricier_wins_at_10']!s:5} "
              f"{s['pricier_wins_at_20']!s:5} {s['pricier_wins_at_30']!s:5}  "
              f"break-even: {'none up to 30' if be is None else f'EUR {be:.1f}/h'}")
    summary, sweep_df = pd.DataFrame(summaries), pd.concat(sweeps, ignore_index=True)
    summary.to_csv(OUT / "persona_results.csv", index=False, encoding="utf-8")
    sweep_df.round(4).to_csv(OUT / "persona_sweep.csv", index=False, encoding="utf-8")
    # The chart uses the fine (EUR 0.10) grid so the steps sit exactly at the break-even values.
    chart(summary, pd.concat(fines, ignore_index=True), OUT / "persona_breakeven.png")
    write_worked_examples(cfg, listings, sights)
    print("Wrote outputs/persona_results.csv, persona_sweep.csv, persona_breakeven.png, worked_examples.md")


if __name__ == "__main__":
    main()
