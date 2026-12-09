"""Candidate set, ranking, comparison card and honest verdict (brief, sections 2 and 4)."""
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import yaml

from src.cost_model import trip_costs
from src.itinerary import assign_days, plan_for_listing
from src.routing import RoutingParams

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class TripInputs:
    """User inputs (brief, section 3). None means 'not set by the user'."""
    stay_budget_eur: float
    nights: int = 4
    guests: int = 2
    premium_window_eur: float = 40
    sight_ids: list[str] = field(default_factory=list)
    value_of_time_eur_per_hour: float = 10
    mobility: str | None = None            # 'walk_ok' / 'minimise_walking'
    room_type: str | None = None           # any value of the data's room_type, or None = any
    need_separate_bedrooms: bool | None = None

    def validate(self):
        assert 1 <= self.nights <= 14, "nights must be 1-14"
        assert 1 <= self.guests <= 8, "guests must be 1-8"
        assert self.stay_budget_eur > 0, "stay budget must be > 0"
        assert 0 <= self.premium_window_eur <= 100, "premium window must be 0-100"
        assert 1 <= len(self.sight_ids) <= 20, "choose 1-20 sights"
        assert 0 <= self.value_of_time_eur_per_hour <= 50, "value of time must be 0-50"
        assert self.mobility in (None, "walk_ok", "minimise_walking")


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_listings(cfg: dict) -> pd.DataFrame:
    return pd.read_csv(ROOT / cfg["data"]["clean_path"], encoding="utf-8")


def load_sights(cfg: dict) -> pd.DataFrame:
    return pd.read_csv(ROOT / cfg["data"]["sights_path"], encoding="utf-8")


def candidate_set(listings: pd.DataFrame, inp: TripInputs, rooms_max_guests: int = 2) -> pd.DataFrame:
    """Listings that fit the group, the budget (+ premium window) and the length of the trip."""
    max_stay = inp.stay_budget_eur + inp.premium_window_eur
    mask = (listings["accommodates"] >= inp.guests) & (listings["price"] * inp.nights <= max_stay)
    # A room's price may cover only ONE room even when `accommodates` counts several
    # (e.g. "Rooms in a country house", 35.67 EUR, "accommodates 4"). The data cannot tell
    # these apart, so larger groups are matched only with entire homes, whose price covers
    # the whole place. See config: model.rooms_max_guests.
    if inp.guests > rooms_max_guests:
        mask &= listings["room_type"] == "Entire home/apt"
    # The trip must fit the host's stay limits: a 7-night minimum cannot be booked for 4 nights,
    # and a 3-night maximum cannot be booked for 5.
    mask &= (listings["minimum_nights"] <= inp.nights) & (listings["maximum_nights"] >= inp.nights)
    if inp.room_type:
        mask &= listings["room_type"] == inp.room_type
    if inp.need_separate_bedrooms:
        # "Separate bedrooms" read as: whole place with at least 2 bedrooms.
        mask &= (listings["room_type"] == "Entire home/apt") & (listings["bedrooms"] >= 2)
    out = listings[mask].copy()
    # Flag listings that are only in because of the premium window, so the UI can say so.
    out["over_budget"] = out["price"] * inp.nights > inp.stay_budget_eur
    return out


FREE_DAY_NAME = "Free day: into the city centre"


def free_days(sights: pd.DataFrame, n_free: int, cfg: dict) -> list[pd.DataFrame]:
    """One 'day' per night without planned sights: a round trip from the stay to the city centre.
    Why: a guest goes out every day, not only on sightseeing days. Counting only sightseeing days
    made location matter LESS for longer stays, which is backwards (config: itinerary.free_day_*)."""
    it = cfg["itinerary"]
    if n_free <= 0 or not it.get("free_day_trips", False):
        return []
    centre = sights[sights["sight_id"] == it["free_day_destination"]].iloc[[0]].copy()
    centre["sight_id"] = "free_day_centre"
    centre["name"] = FREE_DAY_NAME
    centre["visit_minutes"] = 0  # free time, not a costed visit
    return [centre.reset_index(drop=True) for _ in range(n_free)]


def recommend(inp: TripInputs, cfg: dict | None = None, listings: pd.DataFrame | None = None,
              sights: pd.DataFrame | None = None) -> dict:
    """Run the whole engine. Returns a dict with everything the UI needs."""
    inp.validate()
    cfg = cfg or load_config()
    listings = load_listings(cfg) if listings is None else listings
    sights = load_sights(cfg) if sights is None else sights

    mobility = inp.mobility or cfg["model"]["default_mobility"]
    p = RoutingParams.from_config(cfg, mobility)
    chosen = sights[sights["sight_id"].isin(inp.sight_ids)].reset_index(drop=True)
    # At most `max_sights_per_day` sights a day and one day per night. Too many sights used to
    # raise an error that crashed the app (found by src/stress_test.py); now the guest is told.
    per_day = cfg["itinerary"]["max_sights_per_day"]
    if len(chosen) > per_day * inp.nights:
        return {"ok": False, "message": (
            f"{len(chosen)} sights do not fit in {inp.nights} night(s): the plan has at most "
            f"{per_day} sights a day, so {inp.nights} night(s) fit at most {per_day * inp.nights} "
            "sights. Choose fewer sights or add nights.")}
    days = assign_days(chosen, inp.nights, cfg["itinerary"]["max_sights_per_day"],
                       cfg["itinerary"]["kmeans_random_state"], cfg["itinerary"]["max_day_radius_km"])

    days = days + free_days(sights, inp.nights - len(days), cfg)

    cands = candidate_set(listings, inp, cfg["model"]["rooms_max_guests"])
    if cands.empty:
        return {"ok": False, "message": "No listing fits your group size and budget. "
                                        "Try a higher budget or fewer guests."}

    ranked = trip_costs(cands, days, inp.nights, inp.guests, inp.value_of_time_eur_per_hour, p)
    # Ties broken by listing id so the ranking is fully deterministic.
    ranked = ranked.sort_values(["total_cost", "id"]).reset_index(drop=True)
    best = ranked.iloc[0]
    cheapest = ranked.sort_values(["price", "total_cost", "id"]).iloc[0]
    # When the cheapest is also the best, the page compares it with the closest alternative
    # instead of with itself (found by src/stress_test.py: about half of all searches).
    same = best["id"] == cheapest["id"]
    alternative = closest_alternative(ranked, cheapest) if same else None

    return {
        "ok": True,
        "inputs": inp,
        "mobility_used": mobility,
        "params": p,
        "days": days,
        "ranked": ranked,
        "top5": ranked.head(5),
        "best": best,
        "cheapest": cheapest,
        "comparison": compare(cheapest, best),
        "verdict": verdict(cheapest, best, inp.value_of_time_eur_per_hour),
        "cheapest_is_best": bool(same),
        "alternative": alternative,
        "alternative_comparison": None if alternative is None else compare(best, alternative),
        "break_even": break_even_vs(ranked, cheapest, inp.guests) if same else None,
        "plan": plan_for_listing(best, days, p),
        "n_candidates": len(ranked),
    }


def vot_text(v: float) -> str:
    """Value of time as the guest typed it: 20 -> '20', 22.3 -> '22.3' (never rounded to 22)."""
    return f"{v:.2f}".rstrip("0").rstrip(".")


def compare(cheapest: pd.Series, best: pd.Series) -> dict:
    """Best-total minus cheapest-nightly, per component (negative = best is cheaper)."""
    cols = ["price", "stay_cost", "transport_cost", "time_cost", "total_cost", "cash_cost",
            "travel_hours", "transit_legs"]
    return {c: float(best[c] - cheapest[c]) for c in cols}


def closest_alternative(ranked: pd.DataFrame, cheapest: pd.Series) -> pd.Series | None:
    """The stay with the lowest total among those with a HIGHER nightly price than the cheapest:
    the pricier stay that comes closest to beating it. None if no pricier listing fits."""
    pricier = ranked[ranked["price"] > cheapest["price"]]  # `ranked` is already sorted by total, id
    return None if pricier.empty else pricier.iloc[0]


def break_even_vs(ranked: pd.DataFrame, cheapest: pd.Series, guests: int) -> dict:
    """Lowest value of time (EUR/hour per person) at which SOME pricier listing's total would
    drop below this listing's total. Exact, from the README formulas only:

        total(v) = cash_cost + travel_hours * v * guests
        listing j ties the cheapest c when  v = (cash_j - cash_c) / ((hours_c - hours_j) * guests)

    Only pricier listings that save travel time (hours_j < hours_c) can ever win. Above the
    returned value at least one pricier stay beats this one (it may be a different stay from the
    closest alternative shown, which is the closest one at the guest's own value of time)."""
    pricier = ranked[ranked["price"] > cheapest["price"]]
    if pricier.empty:
        return {"status": "no_pricier"}
    faster = pricier[pricier["travel_hours"] < cheapest["travel_hours"]]
    if faster.empty:
        return {"status": "none_faster"}
    v = (faster["cash_cost"] - cheapest["cash_cost"]) / (
        (cheapest["travel_hours"] - faster["travel_hours"]) * guests)
    return {"status": "ok", "value_of_time": float(v.min())}


def verdict(cheapest: pd.Series, best: pd.Series, value_of_time: float) -> dict:
    """Plain-language verdict. Every number comes from the two rows, nothing else."""
    if best["id"] == cheapest["id"]:
        # One listing, not two: never word it as a comparison between two stays.
        return {
            "winner": "cheaper",
            "text": "Your cheapest option is also your best total trip cost: no pricier, "
                    "better-located stay is worth it for your trip.",
        }
    d = compare(cheapest, best)

    def diff(x: float, fmt: str, unit_before: str = "", unit_after: str = "") -> str:
        # Word the difference by its sign, so the text is never wrong (e.g. "saves EUR -3").
        if round(x, 2) == 0:
            return "the same"
        word = "more" if x > 0 else "less"
        return f"{unit_before}{abs(x):{fmt}}{unit_after} {word}"

    text = (
        f"{'Another listing at the same nightly price' if round(d['price'], 2) == 0 else 'The better-located listing'}"
        f" wins for your trip. Compared with the cheapest listing: "
        f"stay {diff(d['stay_cost'], '.2f', 'EUR ')}, "
        f"transport {diff(d['transport_cost'], '.2f', 'EUR ')}, "
        f"travel time {diff(d['travel_hours'], '.1f', '', ' hours')} "
        f"(worth {diff(d['time_cost'], '.2f', 'EUR ')} at EUR {vot_text(value_of_time)}/hour per person). "
        f"Total saving: EUR {-d['total_cost']:.2f}."
    )
    if d["cash_cost"] > 0:
        # Honesty: the win comes from time, not money. Say so explicitly.
        text += (f" In cash alone you pay EUR {d['cash_cost']:.2f} more; "
                 "the saving is in your time, not your wallet.")
    return {"winner": "pricier", "text": text}
