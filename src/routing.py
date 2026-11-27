"""Distances and leg modes (straight-line routing mode).

One "leg" = one trip between two points (listing -> sight, sight -> sight, sight -> listing).
For each leg we decide walk vs. transit and compute time and fare. All functions work on
plain numbers *or* numpy arrays, so the same code handles one leg or 10,000 listings at once.

Formulas (see README, "Cost model"):
    d_km  = haversine_km * detour_factor
    walk     if d_km <= max_walk_km:  t_h = d_km / walk_speed_kmh                         fare = 0
    transit  otherwise:               t_h = d_km / transit_speed_kmh + transit_wait_min/60 fare = fare_per_trip_eur
"""
from dataclasses import dataclass

import numpy as np

EARTH_RADIUS_KM = 6371.0  # mean Earth radius, the standard value for haversine


@dataclass(frozen=True)
class RoutingParams:
    """The routing assumptions from config.yaml, bundled so functions take one argument."""
    detour_factor: float
    walk_speed_kmh: float
    transit_speed_kmh: float
    transit_wait_min: float
    max_walk_km: float
    fare_per_trip_eur: float

    @classmethod
    def from_config(cls, cfg: dict, mobility: str) -> "RoutingParams":
        m = cfg["model"]
        return cls(
            detour_factor=m["detour_factor"],
            walk_speed_kmh=m["walk_speed_kmh"],
            transit_speed_kmh=m["transit_speed_kmh"],
            transit_wait_min=m["transit_wait_min"],
            max_walk_km=m["max_walk_km"][mobility],
            fare_per_trip_eur=m["fare_per_trip_eur"],
        )


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km. Accepts scalars or numpy arrays (broadcasting)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))


def route_km(lat1, lon1, lat2, lon2, p: RoutingParams):
    """Approximate travel distance: straight line stretched by the detour factor.
    Note: the brief's pseudo-code applies the detour factor twice (once in d_km, again in t).
    We apply it once, here, and use this distance both for the walk/transit decision and the time."""
    return haversine_km(lat1, lon1, lat2, lon2) * p.detour_factor


def is_transit(d_km, p: RoutingParams):
    return np.asarray(d_km) > p.max_walk_km


def leg_hours(d_km, p: RoutingParams):
    d_km = np.asarray(d_km, dtype=float)
    walk_h = d_km / p.walk_speed_kmh
    transit_h = d_km / p.transit_speed_kmh + p.transit_wait_min / 60
    return np.where(is_transit(d_km, p), transit_h, walk_h)


def leg_fare(d_km, p: RoutingParams):
    """Fare for ONE person on this leg."""
    return np.where(is_transit(d_km, p), p.fare_per_trip_eur, 0.0)


def describe_leg(d_km: float, p: RoutingParams) -> dict:
    """Everything the UI needs to show one leg."""
    return {
        "mode": "transit" if is_transit(d_km, p) else "walk",
        "distance_km": float(d_km),
        "hours": float(leg_hours(d_km, p)),
        "fare_per_person_eur": float(leg_fare(d_km, p)),
    }
