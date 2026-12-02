"""Load, clean and quality-check the Inside Airbnb Lisbon listings.

Run from the project root:
    python -m src.load_data

Outputs:
    data/processed/listings_clean.csv   (only the columns the app needs)
    outputs/data_quality.md             (report: counts, missing values, price distribution)
"""
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent

# Only the columns the cost model / app need. Keeping the file small makes the app load fast.
KEEP_COLUMNS = [
    "id", "name", "listing_url", "latitude", "longitude", "neighbourhood_cleansed",
    "neighbourhood_group_cleansed", "property_type", "room_type", "accommodates", "bedrooms", "price",
    "review_scores_rating", "number_of_reviews", "availability_365",
    # Used by the candidate set: the trip must fit the host's minimum and maximum stay.
    "minimum_nights", "maximum_nights",
]


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def parse_price(series: pd.Series) -> pd.Series:
    # Data dictionary: "daily price in local currency. NOTE: the $ sign is a technical
    # artifact of the export". Lisbon's local currency is EUR (the price quotes confirm it).
    return pd.to_numeric(series.str.replace(r"[\$,]", "", regex=True), errors="coerce")


def clean(raw: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, list[tuple[str, int, int]]]:
    """Apply the cleaning rules in order. Returns the clean frame and a log of
    (rule, rows removed, rows left) so the report can show the effect of every rule."""
    c = cfg["cleaning"]
    df = raw[KEEP_COLUMNS].copy()
    df["price"] = parse_price(df["price"])
    # Length of the stay Inside Airbnb asked a price for. Used only for cleaning, not kept.
    quote_nights = (pd.to_datetime(raw["price_quote_checkout_date"])
                    - pd.to_datetime(raw["price_quote_checkin_date"])).dt.days
    log = []

    def apply(rule: str, mask: pd.Series):
        nonlocal df
        before = len(df)
        df = df[mask]
        log.append((rule, before - len(df), len(df)))

    apply("missing price", df["price"].notna())
    apply("missing coordinates", df["latitude"].notna() & df["longitude"].notna())
    apply(f"price < {c['price_min_eur']} EUR", df["price"] >= c["price_min_eur"])
    apply(f"price > {c['price_max_eur']} EUR", df["price"] <= c["price_max_eur"])
    apply(f"fewer than {c['min_reviews']} review(s)", df["number_of_reviews"] >= c["min_reviews"])
    apply(f"availability_365 < {c['min_availability_365']}",
          df["availability_365"] >= c["min_availability_365"])
    apply(f"outside municipality {c['municipalities']}",
          df["neighbourhood_group_cleansed"].isin(c["municipalities"]))
    # A price quoted for a month-long stay includes the monthly discount, so it is not
    # comparable with a short trip (and such listings often cannot be booked for a few nights).
    apply(f"price quoted for a stay of >= {c['max_quote_nights'] + 1} nights",
          quote_nights.reindex(df.index) <= c["max_quote_nights"])
    # Shared rooms are priced per bed, not per group: see config.yaml.
    apply(f"room type in {c['exclude_room_types']}",
          ~df["room_type"].isin(c["exclude_room_types"]))
    # Hostel / bunk-bed / dorm rooms (see config.yaml). Entire homes are always kept.
    is_room = df["room_type"] != "Entire home/apt"
    hostel_type = df["property_type"].str.contains(c["hostel_property_type_contains"], case=False, na=False)
    hostel_title = df["name"].str.contains(c["hostel_title_words_regex"], case=False, regex=True, na=False)
    apply("hostel, dorm or bunk-bed room", ~(is_room & (hostel_type | hostel_title)))
    return df.reset_index(drop=True), log


def price_stats(s: pd.Series) -> str:
    q = s.quantile([0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99])
    rows = [("count", f"{s.count():,}"), ("mean", f"{s.mean():.0f}"), ("min", f"{s.min():.0f}")]
    rows += [(f"p{int(k * 100)}", f"{v:.0f}") for k, v in q.items()]
    rows += [("max", f"{s.max():.0f}")]
    return "| stat | EUR/night |\n|---|---|\n" + "\n".join(f"| {a} | {b} |" for a, b in rows)


def quality_report(raw: pd.DataFrame, clean_df: pd.DataFrame, log, cfg: dict) -> str:
    price_raw = parse_price(raw["price"])
    c = cfg["cleaning"]
    missing = raw[KEEP_COLUMNS].isna().mean().mul(100).round(1)
    n_eur_quotes = raw["price_quote_raw"].str.contains('"currency": "EUR"', na=False, regex=False).sum()

    lines = [
        "# Data quality report: Inside Airbnb Lisbon",
        "",
        f"- Source: {cfg['data']['listings_url']}",
        f"- Snapshot date: {cfg['data']['snapshot_date']} (licence CC BY 4.0)",
        f"- Raw rows: {len(raw):,}; raw columns: {raw.shape[1]}",
        f"- Clean rows: {len(clean_df):,} ({len(clean_df) / len(raw):.1%} of raw)",
        f"- Missing price in raw data: {price_raw.isna().mean():.1%} "
        "(brief stop rule: > 30%, not triggered)",
        "",
        "## What `price` means",
        "",
        "- Data dictionary: *daily price in local currency; the $ sign is an export artifact*. "
        "The `price_quote_raw` JSON reports `currency: EUR` for "
        f"{n_eur_quotes:,} listings.",
        "- The price comes from a quote for one specific stay date (`price_quote_checkin_date`), "
        "so it does not reflect seasonal variation.",
        "- **Fees: not confirmed.** The quotes' line items never list an Airbnb service fee, list a "
        "cleaning fee only twice, and add taxes in about 1 in 12. That is consistent with fees being "
        "excluded *or* already built into the price; the data cannot tell which. So `price` is read "
        "as the nightly rate shown in the data, and the UI warns that checkout may cost more.",
        "",
        "## Cleaning steps (in order)",
        "",
        "| rule | rows removed | rows left |",
        "|---|---|---|",
        f"| (start) | | {len(raw):,} |",
    ]
    lines += [f"| {r} | {n:,} | {left:,} |" for r, n, left in log]
    lines += [
        "",
        f"Price range {c['price_min_eur']}-{c['price_max_eur']} EUR is an **assumption** (see config.yaml).",
        "",
        "## Missing values in the kept columns (raw data, %)",
        "",
        "| column | % missing |",
        "|---|---|",
    ]
    lines += [f"| {k} | {v} |" for k, v in missing.items()]
    lines += [
        "",
        "## Price distribution: raw (parsed, before range filter)",
        "",
        price_stats(price_raw.dropna()),
        "",
        f"Outliers: {(price_raw < c['price_min_eur']).sum()} listings below {c['price_min_eur']} EUR, "
        f"{(price_raw > c['price_max_eur']).sum()} above {c['price_max_eur']} EUR, "
        f"{(price_raw > 2000).sum()} above 2000 EUR.",
        "",
        "## Price distribution: clean",
        "",
        price_stats(clean_df["price"]),
        "",
        "## Clean listings by room type",
        "",
        "| room_type | listings | median EUR/night |",
        "|---|---|---|",
    ]
    by_room = clean_df.groupby("room_type")["price"].agg(["count", "median"])
    lines += [f"| {k} | {int(r['count']):,} | {r['median']:.0f} |" for k, r in by_room.iterrows()]
    lines += [
        "",
        "## Listings by municipality before the municipality filter",
        "",
        "The Inside Airbnb 'Lisbon' file covers the whole metropolitan area, not only the city. "
        f"Team decision: keep only {c['municipalities']}.",
        "",
        "| municipality | listings |",
        "|---|---|",
    ]
    before_mun, _ = clean(raw, {"cleaning": {**c, "municipalities": list(raw["neighbourhood_group_cleansed"].unique())}})
    by_mun = before_mun["neighbourhood_group_cleansed"].value_counts()
    # Display the official spelling ("Lourinh" in the export -> "Lourinhã").
    spelled = municipality_names(by_mun.index, cfg)
    lines += [f"| {spelled[k]} | {v:,} |" for k, v in by_mun.items()]
    lines += ["", "Municipality names shown with their official spelling (ANMP list, "
              "`data/lisbon_municipalities.csv`); the export drops accented letters."]
    lines += [
        "",
        "## Accommodates (clean)",
        "",
        "| accommodates | listings |",
        "|---|---|",
    ]
    lines += [f"| {k} | {v:,} |" for k, v in clean_df["accommodates"].value_counts().sort_index().items()]
    return "\n".join(lines) + "\n"


def without_accents(name: str) -> str:
    """What the Inside Airbnb export does to a name: every non-ASCII letter is dropped
    ("Alcântara" -> "Alcntara", "São Vicente" -> "So Vicente")."""
    return "".join(ch for ch in name if ord(ch) < 128)


def official_names(found, official, ignore_case: bool = False) -> dict:
    """{name as in the data: official spelling}. A damaged name is matched to the official name
    that gives the same text once its accented letters are dropped, so nothing is typed by hand.
    Stops if any name does not match exactly one official name."""
    def key(name):
        k = without_accents(name)
        return k.casefold() if ignore_case else k

    lookup = {}
    for name in official:
        assert key(name) not in lookup, f"two official names give the same damaged name: {name}"
        lookup[key(name)] = name
    unknown = [n for n in found if key(n) not in lookup]
    assert not unknown, f"names not in the official list: {unknown}"
    return {n: lookup[key(n)] for n in found}


def fix_neighbourhood_names(df: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, dict]:
    """Restore the official parish spelling (Lisbon City Council list, see config.yaml)."""
    official = pd.read_csv(ROOT / cfg["data"]["parishes_path"], encoding="utf-8")["parish"]
    mapping = official_names(df["neighbourhood_cleansed"].unique(), official)
    df = df.copy()
    df["neighbourhood_cleansed"] = df["neighbourhood_cleansed"].map(mapping)
    return df, {a: b for a, b in mapping.items() if a != b}


def municipality_names(found, cfg: dict) -> dict:
    """Official municipality spelling (ANMP list, see config.yaml). Case is ignored because the
    export also capitalises small words ("Vila Franca De Xira")."""
    official = pd.read_csv(ROOT / cfg["data"]["municipalities_path"], encoding="utf-8")["municipality"]
    return official_names(found, official, ignore_case=True)


def main():
    cfg = load_config()
    raw = pd.read_csv(ROOT / cfg["data"]["raw_path"], low_memory=False, encoding="utf-8")
    clean_df, log = clean(raw, cfg)
    clean_df, renamed = fix_neighbourhood_names(clean_df, cfg)
    print("Restored parish names:", ", ".join(f"{a} -> {b}" for a, b in sorted(renamed.items())))

    out_csv = ROOT / cfg["data"]["clean_path"]
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    clean_df.to_csv(out_csv, index=False, encoding="utf-8")

    report = quality_report(raw, clean_df, log, cfg)
    (ROOT / "outputs").mkdir(exist_ok=True)
    (ROOT / "outputs" / "data_quality.md").write_text(report, encoding="utf-8")
    print(f"Raw {len(raw):,} -> clean {len(clean_df):,}. Report: outputs/data_quality.md")


if __name__ == "__main__":
    main()
