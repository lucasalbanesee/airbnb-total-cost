"""Folium maps for the results page (brief, section 2): the same listings coloured by
nightly price vs. by total trip cost.

Colour: one blue hue, light = cheaper, dark = more expensive, in 5 bins (quintiles of the
candidate set). The same scale is used on both maps, so only the metric changes.
"""
import folium
import numpy as np
import pandas as pd

# Sequential blue ramp (dataviz reference palette, ordinal steps 250-650).
BIN_COLOURS = ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"]
# Drawing 7,000+ markers twice makes the page slow, so we draw a fixed random sample.
# The bins (and so the legend) are still computed on ALL candidates.
MAX_POINTS = 2000
SAMPLE_SEED = 42
LISBON_CENTER = (38.725, -9.15)


def quintile_edges(values: pd.Series) -> np.ndarray:
    """6 bin edges (min, p20, p40, p60, p80, max)."""
    return np.quantile(values, [0, 0.2, 0.4, 0.6, 0.8, 1.0])


def bin_index(values: pd.Series, edges: np.ndarray) -> np.ndarray:
    # Inner edges only, so every value lands in bin 0-4 (the max goes in the last bin).
    return np.clip(np.searchsorted(edges[1:-1], values, side="right"), 0, 4)


def legend_rows(edges: np.ndarray) -> list[tuple[str, str]]:
    """(colour, "EUR a - b") for each bin, for the legend under the map."""
    return [(BIN_COLOURS[i], f"€{edges[i]:,.0f} – €{edges[i + 1]:,.0f}") for i in range(5)]


def points_to_draw(ranked: pd.DataFrame, always_ids: list) -> pd.DataFrame:
    """A fixed sample of the candidates, always including the highlighted listings."""
    if len(ranked) <= MAX_POINTS:
        return ranked
    must = ranked[ranked["id"].isin(always_ids)]
    rest = ranked[~ranked["id"].isin(always_ids)].sample(MAX_POINTS - len(must), random_state=SAMPLE_SEED)
    return pd.concat([rest, must])  # highlighted ones drawn last, so on top


def build_map(ranked: pd.DataFrame, metric: str, sights: pd.DataFrame, best_id, cheapest_id,
              nights: int) -> tuple[folium.Map, list[tuple[str, str]]]:
    """metric is 'price' (EUR/night) or 'total_cost' (EUR for the whole trip)."""
    edges = quintile_edges(ranked[metric])
    pts = points_to_draw(ranked, [best_id, cheapest_id]).copy()
    pts["bin"] = bin_index(pts[metric], edges)

    # Standard OpenStreetMap tiles: free and need no API key (CartoDB tiles now need one).
    m = folium.Map(location=LISBON_CENTER, zoom_start=12, tiles="OpenStreetMap",
                   control_scale=True)
    for row in pts.itertuples():
        special = row.id in (best_id, cheapest_id)
        label = ("BEST TOTAL · " if row.id == best_id else "") + \
                ("CHEAPEST NIGHTLY · " if row.id == cheapest_id else "")
        tip = (f"{label}{row.name}<br>€{row.price:,.0f}/night · stay €{row.stay_cost:,.0f} "
               f"({nights} nights)<br>total trip cost €{row.total_cost:,.0f} "
               f"(cash €{row.cash_cost:,.0f})")
        folium.CircleMarker(
            location=(row.latitude, row.longitude),
            radius=9 if special else 4,
            color="#1a1a1a" if special else "#ffffff",  # dark ring marks the 2 compared listings
            weight=3 if special else 0.8,
            fill=True, fill_color=BIN_COLOURS[row.bin], fill_opacity=0.9,
            tooltip=tip,
        ).add_to(m)

    for s in sights.itertuples():
        folium.Marker(location=(s.lat, s.lon), tooltip=f"Sight: {s.name}",
                      icon=folium.Icon(color="lightgray", icon_color="#333333", icon="star")).add_to(m)
    return m, legend_rows(edges)
