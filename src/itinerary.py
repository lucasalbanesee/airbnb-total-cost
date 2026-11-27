"""Day-by-day plan: (1) group sights into days, (2) order each day's sights for a listing.

Step 1 does not depend on the listing, so every listing is compared on the SAME days.
Step 2 does depend on the listing: each day is a loop listing -> sights -> listing, and the
best visiting order is the one with the least travel time (brief, section 5).

Speed trick for step 2 (exact, not an approximation):
A day route is  listing -> s_first -> ... -> s_last -> listing.
The middle part (sight to sight) does not involve the listing at all. So for every pair
(first, last) we find the fastest middle path ONCE (brute force over permutations, at most
6 sights = 720 orders). Then, for each listing, we only have to try every (first, last) pair:
    time = t(listing, first) + best_middle[first, last] + t(last, listing)
This gives exactly the same answer as brute-forcing every listing, but runs in a fraction
of a second for 13,000 listings.
"""
import math
from itertools import permutations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans

from src.routing import RoutingParams, describe_leg, haversine_km, is_transit, leg_hours, route_km


# ---------------------------------------------------------------- step 1: group into days
def assign_days(sights: pd.DataFrame, nights: int, max_per_day: int = 6,
                random_state: int = 42, max_radius_km: float | None = None) -> list[pd.DataFrame]:
    """Split the chosen sights into days by geographic proximity (one area per day).

    1. Start with the fewest days that fit at `max_per_day` sights per day,
       ceil(n_sights / max_per_day), grouped by k-means.
    2. While a day is a problem and there are fewer days than `nights` (and than sights),
       split the worst day in two (k-means on that day's sights only). A problem day has
       more than `max_per_day` sights (fixed first) or a sight more than `max_radius_km`
       from the day's centre (the most spread-out day is split first).
    3. If days are still over-full at the maximum, move sights to the nearest non-full day.
    Why: one day per night split Belem over 3 separate days; forcing the fewest days mixed
    areas (Padrao in Belem with Pink Street in Cais do Sodre, 6 km apart), because an
    over-full day pushed sights into another area's day. Splitting keeps each area together.

    Returns a list of DataFrames (one per day), ordered west -> east so the output is stable.
    """
    n = len(sights)
    if n == 0:
        return []
    min_days = math.ceil(n / max_per_day)
    max_days = min(nights, n)
    if min_days > max_days:
        raise ValueError(
            f"{n} sights do not fit in {nights} day(s) at max {max_per_day} per day. "
            "Choose fewer sights or more nights.")

    coords = _coords(sights)
    labels = _kmeans(coords, min_days, random_state)
    while len(np.unique(labels)) < max_days:
        worst = _worst_day(sights, labels, max_per_day, max_radius_km)
        if worst is None:
            break  # every day is fine
        members = np.where(labels == worst)[0]
        halves = _kmeans(coords[members], 2, random_state)
        labels[members[halves == 1]] = labels.max() + 1

    # Last resort (only when every night already has its own day): enforce the size limit.
    labels = _relabel(labels)
    centers = np.array([coords[labels == k].mean(axis=0) for k in range(labels.max() + 1)])
    labels = _enforce_max_per_day(coords, labels, centers, max_per_day)

    days = [sights[labels == k] for k in range(labels.max() + 1)]
    days = [d for d in days if len(d) > 0]
    days.sort(key=lambda d: d["lon"].mean())
    return [d.reset_index(drop=True) for d in days]


def _coords(sights: pd.DataFrame) -> np.ndarray:
    # Scale longitude by cos(latitude): at Lisbon's latitude one degree of longitude is
    # only ~78% as long as one degree of latitude, and k-means should see real distances.
    return np.column_stack([
        sights["lat"].to_numpy(),
        sights["lon"].to_numpy() * np.cos(np.radians(sights["lat"].mean())),
    ])


def _kmeans(coords: np.ndarray, k: int, random_state: int) -> np.ndarray:
    if k == 1:
        return np.zeros(len(coords), dtype=int)
    return KMeans(n_clusters=k, n_init=10, random_state=random_state).fit(coords).labels_.copy()


def _relabel(labels: np.ndarray) -> np.ndarray:
    """Renumber day labels as 0, 1, 2, ... without gaps."""
    return np.unique(labels, return_inverse=True)[1]


def spread_km(day: pd.DataFrame) -> float:
    """Largest straight-line distance from a sight to the centre (mean lat/lon) of its day."""
    d = haversine_km(day["lat"].mean(), day["lon"].mean(), day["lat"].to_numpy(), day["lon"].to_numpy())
    return float(np.max(d))


def _worst_day(sights, labels, max_per_day, max_radius_km):
    """Label of the day to split next, or None. Over-full days first (largest first), then the
    most spread-out day beyond `max_radius_km`. A day with one sight is never split."""
    days = [k for k in np.unique(labels) if (labels == k).sum() > 1]
    over = [k for k in days if (labels == k).sum() > max_per_day]
    if over:
        return max(over, key=lambda k: (labels == k).sum())
    if max_radius_km is None:
        return None
    spread = {k: spread_km(sights[labels == k]) for k in days}
    too_wide = [k for k in days if spread[k] > max_radius_km]
    return max(too_wide, key=spread.get) if too_wide else None


def day_radius_km(sights: pd.DataFrame, labels: np.ndarray) -> float:
    """Largest spread of any day (see spread_km); used to report and test compactness."""
    return max(spread_km(sights[labels == k]) for k in np.unique(labels))


def _enforce_max_per_day(coords, labels, centers, max_per_day):
    """k-means does not limit cluster size. While a day has too many sights, move the
    sight that is closest to another (non-full) day's centre into that day."""
    while True:
        sizes = np.bincount(labels, minlength=len(centers))
        over = np.where(sizes > max_per_day)[0]
        if len(over) == 0:
            return labels
        c = over[0]
        best = None  # (distance, sight index, target day)
        for i in np.where(labels == c)[0]:
            for k in range(len(centers)):
                if k != c and sizes[k] < max_per_day:
                    d = np.linalg.norm(coords[i] - centers[k])
                    if best is None or d < best[0]:
                        best = (d, i, k)
        labels[best[1]] = best[2]


# ---------------------------------------------------------------- step 2: order the sights
def best_middle_paths(day: pd.DataFrame, p: RoutingParams):
    """For every (first, last) pair of sights in a day, the fastest path that visits all
    sights of the day starting at `first` and ending at `last`.

    Returns dict with k x k arrays: hours, transit_legs, km, and `order[(f, l)]` (tuple of
    sight positions). Pairs that are impossible (first == last with >1 sight) get inf hours.
    """
    k = len(day)
    lat, lon = day["lat"].to_numpy(), day["lon"].to_numpy()
    D = route_km(lat[:, None], lon[:, None], lat[None, :], lon[None, :], p)  # k x k
    T = leg_hours(D, p)
    X = is_transit(D, p).astype(int)

    hours = np.full((k, k), np.inf)
    transit = np.zeros((k, k), dtype=int)
    km = np.zeros((k, k))
    order = {}
    if k == 1:
        hours[0, 0] = 0.0
        order[(0, 0)] = (0,)
    for perm in permutations(range(k)) if k > 1 else []:
        legs = list(zip(perm[:-1], perm[1:]))
        h = sum(T[a, b] for a, b in legs)
        f, l = perm[0], perm[-1]
        if h < hours[f, l]:
            hours[f, l] = h
            transit[f, l] = sum(X[a, b] for a, b in legs)
            km[f, l] = sum(D[a, b] for a, b in legs)
            order[(f, l)] = perm
    return {"hours": hours, "transit_legs": transit, "km": km, "order": order}


def best_day_routes(lat, lon, day: pd.DataFrame, middle: dict, p: RoutingParams) -> dict:
    """Vectorised over many listings: for each listing, the fastest (first, last) choice
    for this day. `lat`, `lon` are arrays of listing coordinates."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    d_out = route_km(lat[:, None], lon[:, None], day["lat"].to_numpy()[None, :],
                     day["lon"].to_numpy()[None, :], p)           # n_listings x k
    t_out = leg_hours(d_out, p)
    x_out = is_transit(d_out, p).astype(int)

    # total[n, f, l] = listing->f + middle(f..l) + l->listing
    total = t_out[:, :, None] + middle["hours"][None, :, :] + t_out[:, None, :]
    k = len(day)
    flat = total.reshape(len(lat), k * k).argmin(axis=1)
    f, l = flat // k, flat % k
    rows = np.arange(len(lat))
    return {
        "hours": total[rows, f, l],
        "transit_legs": x_out[rows, f] + middle["transit_legs"][f, l] + x_out[rows, l],
        "km": d_out[rows, f] + middle["km"][f, l] + d_out[rows, l],
        "first": f,
        "last": l,
    }


def plan_for_listing(listing: pd.Series, days: list[pd.DataFrame], p: RoutingParams) -> list[dict]:
    """Detailed, human-readable plan for ONE listing (used for the day-by-day output)."""
    plan = []
    for i, day in enumerate(days, start=1):
        middle = best_middle_paths(day, p)
        r = best_day_routes([listing["latitude"]], [listing["longitude"]], day, middle, p)
        order = middle["order"][(int(r["first"][0]), int(r["last"][0]))]
        stops = [day.iloc[j] for j in order]

        points = [("Your stay", listing["latitude"], listing["longitude"])]
        points += [(s["name"], s["lat"], s["lon"]) for s in stops]
        points += [("Your stay", listing["latitude"], listing["longitude"])]
        legs = []
        for (n1, a1, o1), (n2, a2, o2) in zip(points[:-1], points[1:]):
            d = float(route_km(a1, o1, a2, o2, p))
            legs.append({"from": n1, "to": n2, **describe_leg(d, p)})
        plan.append({
            "day": i,
            "stops": [{"sight_id": s["sight_id"], "name": s["name"],
                       "visit_minutes": int(s["visit_minutes"])} for s in stops],
            "legs": legs,
        })
    return plan
