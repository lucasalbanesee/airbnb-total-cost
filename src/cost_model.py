"""Total trip cost per listing (brief, section 4). Formulas, exactly as in README:

    stay_cost      = price_per_night * nights
    transport_cost = transit_legs * fare_per_trip_eur * guests
    time_cost      = travel_hours * value_of_time_eur_per_hour * guests
    total_cost     = stay_cost + transport_cost + time_cost
    cash_cost      = stay_cost + transport_cost        (what the guest actually pays)

`transit_legs` and `travel_hours` are summed over every leg of every day's route
(listing -> sights -> listing), using the fastest order for that listing.
"""
import numpy as np
import pandas as pd

from src.itinerary import best_day_routes, best_middle_paths
from src.routing import RoutingParams


def trip_costs(listings: pd.DataFrame, days: list[pd.DataFrame], nights: int, guests: int,
               value_of_time: float, p: RoutingParams) -> pd.DataFrame:
    """Return a copy of `listings` with the cost columns added (one row per listing)."""
    out = listings.copy()
    n = len(out)
    hours = np.zeros(n)
    transit_legs = np.zeros(n, dtype=int)
    km = np.zeros(n)
    for day in days:
        middle = best_middle_paths(day, p)  # listing-independent, computed once per day
        r = best_day_routes(out["latitude"], out["longitude"], day, middle, p)
        hours += r["hours"]
        transit_legs += r["transit_legs"]
        km += r["km"]

    out["stay_cost"] = out["price"] * nights
    out["transit_legs"] = transit_legs
    out["travel_km"] = km
    out["travel_hours"] = hours
    out["transport_cost"] = transit_legs * p.fare_per_trip_eur * guests
    out["time_cost"] = hours * value_of_time * guests
    out["total_cost"] = out["stay_cost"] + out["transport_cost"] + out["time_cost"]
    out["cash_cost"] = out["stay_cost"] + out["transport_cost"]
    return out
