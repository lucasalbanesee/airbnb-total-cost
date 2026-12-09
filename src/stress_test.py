"""Randomised stress test of the engine (no UI, no LLM, no API calls). Run from the project root:

    python -m src.stress_test            # full run (N_SCENARIOS below)
    python -m src.stress_test 50         # quick run with 50 scenarios

Why: to see how often the cheapest-nightly listing is ALSO the best-total listing (the results
page then compares a listing with itself), and to check the engine's invariants on thousands of
random but valid inputs.

How it stays fast (same idea as experiment.py): cash cost and travel hours do not depend on the
value of time, so each scenario runs the full engine ONCE (value of time = 0); for any value v,
    total = cash_cost + travel_hours * v * guests
is then computed for every listing at once. To make sure that shortcut is right, the full engine
is ALSO run at one random value of time per scenario and its best/cheapest/comparison/verdict are
checked against the shortcut and against the README formulas.

Inputs are random, NOT real users: fixed seed, so every run gives the same results.

Outputs (outputs/):
    stress_test_results.csv   one row per scenario x value of time
    stress_test_summary.md    counts, invariant failures, odd cases
"""
import math
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src.dialogue import sights_for_tags
from src.recommend import (TripInputs, break_even_vs, load_config, load_listings, load_sights,
                           recommend)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"

SEED = 20261209
N_SCENARIOS = 2000          # scenarios (inputs without value of time)
VOTS_PER_SCENARIO = 4       # value-of-time values checked per scenario (one of them is 0)
VOT_MAX = 50.0              # input validation limit (recommend.TripInputs)
BE_STEP = 0.10              # grid for the break-even value of time
TAGS = ["culture", "viewpoints", "nightlife", "beaches_river"]  # tags that have sights
EPS = 1e-6
NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")


def random_inputs(rng: np.random.Generator, sights: pd.DataFrame, room_types: list[str]) -> dict:
    nights = int(rng.integers(1, 15))
    guests = int(rng.integers(1, 9))
    # Budget per guest per night, log-uniform 10-300 EUR: includes very tight (often no result)
    # and very loose budgets.
    per_guest_night = math.exp(rng.uniform(math.log(10), math.log(300)))
    budget = round(per_guest_night * guests * nights, 0) or 1.0
    if rng.random() < 0.5:
        k = int(rng.integers(1, len(TAGS) + 1))
        tags = sorted(rng.choice(TAGS, size=k, replace=False).tolist())
        sight_ids, how = sights_for_tags(sights, tags), "tags:" + "+".join(tags)
    else:
        k = int(rng.integers(1, len(sights) + 1))
        sight_ids = sorted(rng.choice(sights["sight_id"].tolist(), size=k, replace=False).tolist())
        how = f"explicit:{k}"
    room = rng.choice([None] + room_types)
    separate = rng.choice([None, False, True]) if guests >= 3 else None
    return dict(stay_budget_eur=float(budget), nights=nights, guests=guests,
                premium_window_eur=float(rng.integers(0, 101)), sight_ids=sight_ids, sights_how=how,
                mobility=str(rng.choice(["walk_ok", "minimise_walking"])),
                room_type=None if room is None else str(room),
                need_separate_bedrooms=None if separate is None else bool(separate))


def pick(ranked: pd.DataFrame, guests: int, v: float) -> tuple[int, int, np.ndarray]:
    """Row positions of (best total, cheapest nightly) at value of time v, with the SAME
    tie-breaks as recommend.py: best = lowest total, then id; cheapest = lowest price, total, id."""
    total = ranked["cash_cost"].to_numpy() + ranked["travel_hours"].to_numpy() * v * guests
    ids, price = ranked["id"].to_numpy(), ranked["price"].to_numpy()
    return int(np.lexsort((ids, total))[0]), int(np.lexsort((ids, total, price))[0]), total


def break_even(ranked: pd.DataFrame, guests: int) -> float | None:
    """Lowest value of time (0.10 grid, up to 50) at which the best total is pricier per night
    than the cheapest; None if that never happens."""
    grid = np.round(np.arange(0, VOT_MAX + BE_STEP / 2, BE_STEP), 2)
    price = ranked["price"].to_numpy()
    cash, hours = ranked["cash_cost"].to_numpy(), ranked["travel_hours"].to_numpy()
    low = price <= price.min() + EPS
    if low.all():
        return None
    # Fast pre-screen over the whole grid at once: lowest total among the cheapest-price listings
    # vs. among all pricier ones. Then confirm with the exact tie-breaks of recommend.py.
    min_low = (cash[low][:, None] + hours[low][:, None] * grid * guests).min(axis=0)
    min_high = (cash[~low][:, None] + hours[~low][:, None] * grid * guests).min(axis=0)
    start = np.flatnonzero(min_high <= min_low + EPS)
    for v in grid[start[0]:] if len(start) else []:
        b, c, _ = pick(ranked, guests, v)
        if price[b] > price[c] + EPS:
            return float(v)
    return None


def check_full_engine(res: dict, inp: TripInputs, fare: float) -> list[str]:
    """Invariant 4: every number in the comparison and verdict recomputes from README formulas."""
    errs = []
    for name, row in (("best", res["best"]), ("cheapest", res["cheapest"])):
        stay = row["price"] * inp.nights
        transport = row["transit_legs"] * fare * inp.guests
        tcost = row["travel_hours"] * inp.value_of_time_eur_per_hour * inp.guests
        for col, want in (("stay_cost", stay), ("transport_cost", transport), ("time_cost", tcost),
                          ("cash_cost", stay + transport), ("total_cost", stay + transport + tcost)):
            if not math.isclose(row[col], want, abs_tol=1e-6):
                errs.append(f"{name}.{col}={row[col]} expected {want}")
    for k, d in res["comparison"].items():
        if not math.isfinite(d):
            errs.append(f"comparison.{k} not finite")
        elif not math.isclose(d, res["best"][k] - res["cheapest"][k], abs_tol=1e-6):
            errs.append(f"comparison.{k} != best - cheapest")
    # Every number written in the verdict must be one of the recomputed values (at the precision
    # written) or the value of time as typed by the user.
    allowed = [abs(v) for v in res["comparison"].values()] + [inp.value_of_time_eur_per_hour]
    for tok in NUM_RE.findall(res["verdict"]["text"]):
        x = float(tok.replace(",", "").rstrip("."))
        dec = len(tok.split(".")[1]) if "." in tok.rstrip(".") else 0
        if not any(abs(round(a, dec) - abs(x)) < 1e-9 for a in allowed):
            errs.append(f"verdict number {tok} not traceable")
    return errs


def run(n_scenarios: int = N_SCENARIOS) -> tuple[pd.DataFrame, dict]:
    cfg = load_config()
    listings, sights = load_listings(cfg), load_sights(cfg)
    fare = cfg["model"]["fare_per_trip_eur"]
    room_types = sorted(listings["room_type"].unique().tolist())
    rng = np.random.default_rng(SEED)
    rows, failures, odd = [], [], {"vot_rounded_in_text": 0, "pricier_wins_with_zero_saving": 0,
                                   "verdict_says_pricier_for_same_price": 0, "display_plus_zero_on_real_diff": 0}

    for s in range(n_scenarios):
        raw = random_inputs(rng, sights, room_types)
        how = raw.pop("sights_how")
        base = dict(scenario=s, sights_how=how, n_sights=len(raw["sight_ids"]),
                    **{k: v for k, v in raw.items() if k != "sight_ids"})
        vots = [0.0] + [round(float(rng.uniform(0, VOT_MAX)), 1) for _ in range(VOTS_PER_SCENARIO - 1)]
        try:
            res0 = recommend(TripInputs(value_of_time_eur_per_hour=0.0, **raw), cfg, listings, sights)
        except Exception as e:  # invariant 5: no crash
            failures.append((s, "crash", repr(e), base))
            continue
        if not res0["ok"]:
            reason = "too many sights" if "do not fit" in res0["message"] else "no listing fits"
            rows.append({**base, "value_of_time": None, "n_candidates": 0, "empty": True,
                         "no_result_reason": reason})
            continue
        ranked = res0["ranked"]
        g = raw["guests"]
        be = break_even(ranked, g)

        # Full engine at one random value of time: shortcut must agree and numbers must recompute.
        v_full = vots[1] if len(vots) > 1 else 0.0
        inp_full = TripInputs(value_of_time_eur_per_hour=v_full, **raw)
        res_full = recommend(inp_full, cfg, listings, sights)
        b, c, _ = pick(ranked, g, v_full)
        if (ranked["id"].iat[b], ranked["id"].iat[c]) != (res_full["best"]["id"], res_full["cheapest"]["id"]):
            failures.append((s, "shortcut != engine", f"v={v_full}", base))
        for e in check_full_engine(res_full, inp_full, fare):
            failures.append((s, "inv4 recompute", e, base))
        if f"{v_full:.0f}" != f"{v_full:g}" and res_full["verdict"]["winner"] == "pricier":
            odd["vot_rounded_in_text"] += 1

        for v in vots:
            b, c, total = pick(ranked, g, v)
            B, C = ranked.iloc[b], ranked.iloc[c]
            same = B["id"] == C["id"]
            tb, tc = total[b], total[c]
            row = {**base, "value_of_time": v, "n_candidates": len(ranked), "empty": False,
                   "cheapest_id": C["id"], "cheapest_price": C["price"],
                   "best_id": B["id"], "best_price": B["price"], "same_listing": bool(same),
                   "same_price_different_listing": bool(not same and abs(B["price"] - C["price"]) < EPS),
                   "extra_cash_eur": round(B["cash_cost"] - C["cash_cost"], 2),
                   "hours_saved": round(C["travel_hours"] - B["travel_hours"], 3),
                   "total_saving_eur": round(tc - tb, 2),
                   "break_even_vot": "none up to 50" if be is None else be}
            if same:
                # Invariant 6: the break-even line shown when cheapest = best must be TRUE.
                be6 = break_even_vs(ranked, C, g)
                row["break_even_line"] = be6.get("value_of_time", be6["status"])
                pricier = ranked["price"].to_numpy() > C["price"] + EPS
                row["has_alternative"] = bool(pricier.any())
                if be6["status"] == "ok":
                    x = be6["value_of_time"]
                    cash, hrs = ranked["cash_cost"].to_numpy(), ranked["travel_hours"].to_numpy()
                    t = lambda vv: cash + hrs * vv * g  # noqa: E731  (README formula)
                    if not (t(x + 0.01)[pricier].min() < t(x + 0.01)[c] - EPS):
                        failures.append((s, "inv6 break-even line", f"no pricier win just above {x}", base))
                    if x - 0.01 >= v and t(x - 0.01)[pricier].min() < t(x - 0.01)[c] - EPS:
                        failures.append((s, "inv6 break-even line", f"pricier wins below {x}", base))
            rows.append(row)
            if tb > tc + EPS:
                failures.append((s, "inv1 best total > cheapest total", f"v={v}", base))
            if B["price"] < C["price"] - EPS:
                failures.append((s, "inv2 best price < cheapest price", f"v={v}", base))
            if v == 0 and B["cash_cost"] > C["cash_cost"] + EPS and not B["transport_cost"] < C["transport_cost"]:
                failures.append((s, "inv3 cash at v=0", f"v={v}", base))
            if any(not math.isfinite(x) for x in (tb, tc, B["cash_cost"], C["cash_cost"])):
                failures.append((s, "inv5 NaN", f"v={v}", base))
            if not same:
                if round(tc - tb, 2) == 0:
                    odd["pricier_wins_with_zero_saving"] += 1
                if abs(B["price"] - C["price"]) < EPS:
                    odd["verdict_says_pricier_for_same_price"] += 1
                diffs = [B[k] - C[k] for k in ("price", "stay_cost", "transport_cost", "cash_cost")]
                diffs += [(B["travel_hours"] - C["travel_hours"]) * v * g, tb - tc]
                if any(0 < abs(d) < 0.005 for d in diffs):
                    odd["display_plus_zero_on_real_diff"] += 1
        if (s + 1) % 100 == 0:
            print(f"  {s + 1}/{n_scenarios} scenarios", flush=True)
    return pd.DataFrame(rows), {"failures": failures, "odd": odd}


def pct(part: int, whole: int) -> str:
    return f"{part:,} / {whole:,} ({100 * part / whole:.1f}%)" if whole else "0 / 0"


def summary_md(df: pd.DataFrame, info: dict, n: int, seconds: float) -> str:
    ok = df[~df["empty"]]
    first = df.drop_duplicates("scenario")
    reasons = first["no_result_reason"].value_counts() if "no_result_reason" in first else {}
    L = [
        "# Stress test: cheapest vs best total (random inputs, not real users)", "",
        f"- Script: `python -m src.stress_test` · seed {SEED} · {n:,} scenarios · "
        f"{VOTS_PER_SCENARIO} values of time each (one is 0) · run time {seconds / 60:.1f} min",
        "- Each scenario: random nights 1-14, guests 1-8, budget (10-300 EUR per guest per night, log-uniform), "
        "premium 0-100, random tags or explicit sights, both mobility options, any room type or one of "
        "the data's room types, separate bedrooms for 3+ guests.",
        f"- Scenarios with no listing that fits the budget/group (app shows a message): "
        f"{pct(int(reasons.get('no listing fits', 0)), n)}",
        f"- Scenarios with more sights than the nights allow (6 a day; app now shows a message, "
        f"before the fix it crashed): {pct(int(reasons.get('too many sights', 0)), n)}",
        f"- Checked rows (scenario x value of time, with results): {len(ok):,}", "",
        "## How often the cheapest is also the best total", "",
        f"- Overall: **{pct(int(ok['same_listing'].sum()), len(ok))}**",
        f"- Different listings with the same nightly price: {pct(int(ok['same_price_different_listing'].sum()), len(ok))}", "",
        "By guests:", "", "| guests | rows | cheapest = best |", "|---|---|---|",
    ]
    for gsz, grp in ok.groupby("guests"):
        L.append(f"| {gsz} | {len(grp):,} | {100 * grp['same_listing'].mean():.1f}% |")
    L += ["", "By value of time (EUR/hour per person):", "", "| value of time | rows | cheapest = best |", "|---|---|---|"]
    bins = [-0.01, 0, 5, 10, 20, 30, 50]
    labels = ["0", "0-5", "5-10", "10-20", "20-30", "30-50"]
    for lab, grp in ok.groupby(pd.cut(ok["value_of_time"], bins, labels=labels), observed=True):
        L.append(f"| {lab} | {len(grp):,} | {100 * grp['same_listing'].mean():.1f}% |")
    scen = ok.drop_duplicates("scenario")
    no_be = (scen["break_even_vot"] == "none up to 50").sum()
    L += ["", f"Scenarios where a pricier stay never wins up to EUR 50/hour: {pct(int(no_be), len(scen))}", "",
          "## Invariants", ""]
    fails = info["failures"]
    names = ["inv1 best total > cheapest total", "inv2 best price < cheapest price", "inv3 cash at v=0",
             "inv4 recompute", "inv5 NaN", "inv6 break-even line", "crash", "shortcut != engine"]
    for nm in names:
        k = sum(1 for f in fails if f[1] == nm)
        L.append(f"- {nm}: **{k} failures**")
    if fails:
        L += ["", "First failures (scenario, check, detail, inputs):", ""]
        L += [f"- {f[0]} · {f[1]} · {f[2]} · {f[3]}" for f in fails[:15]]
    o = info["odd"]
    L += ["", "## Odd cases found", "",
          "- Cheapest = best (counts above): FIXED 2026-12-09. The page no longer compares a listing with itself; "
          "it shows the closest alternative and the break-even line (checked by invariant 6).",
          f"- Cheapest = best with NO pricier listing to compare with: "
          f"{int((ok['same_listing'] & (ok.get('has_alternative') == False)).sum())}",  # noqa: E712
          f"- Best is a different listing but the total saving rounds to EUR 0.00: {o['pricier_wins_with_zero_saving']}",
          f"- Best is a different listing with the SAME nightly price (verdict now says 'another listing at the same "
          "nightly price'): "
          f"{o['verdict_says_pricier_for_same_price']}",
          f"- A real difference smaller than EUR 0.005 that the table would show as +0.00: {o['display_plus_zero_on_real_diff']}",
          f"- Full-engine runs with a decimal value of time where a pricier stay wins: {o['vot_rounded_in_text']}. "
          "FIXED 2026-12-09: the value is now shown as typed (22.3, not 22); invariant 4 checks the verdict text.",
          ]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else N_SCENARIOS
    t0 = time.time()
    df, info = run(n)
    secs = time.time() - t0
    OUT.mkdir(exist_ok=True)
    df.to_csv(OUT / "stress_test_results.csv", index=False)
    (OUT / "stress_test_summary.md").write_text(summary_md(df, info, n, secs), encoding="utf-8")
    print(f"Done in {secs:.0f} s. Wrote outputs/stress_test_results.csv and outputs/stress_test_summary.md")
