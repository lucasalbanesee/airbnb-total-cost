"""Worked example for one hard-coded persona (Milestone M2). Run from the project root:

    python -m src.run_example

Prints the ranking, the comparison card, the verdict, the day plan, and a hand check
of the best listing's total so anyone can reproduce the numbers with a calculator.
"""
import time

from src.recommend import TripInputs, load_config, recommend

# Persona: couple city break (brief, section 12 scenario 2, but with the default value of time).
PERSONA = TripInputs(
    stay_budget_eur=600,          # whole stay, 4 nights -> about 150 EUR/night
    nights=4,
    guests=2,
    sight_ids=["castelo_sao_jorge", "se_lisboa", "miradouro_santa_luzia", "praca_comercio",
               "mosteiro_jeronimos", "torre_belem", "padrao_descobrimentos", "maat",
               "bairro_alto", "miradouro_sao_pedro_alcantara", "ribeira_das_naus"],
    value_of_time_eur_per_hour=10,
    mobility="walk_ok",
)


def eur(x):
    return f"EUR {x:,.2f}"


def main():
    cfg = load_config()
    t0 = time.time()
    res = recommend(PERSONA, cfg)
    elapsed = time.time() - t0
    if not res["ok"]:
        print(res["message"])
        return

    inp, p = res["inputs"], res["params"]
    print("=" * 78)
    print("PERSONA: couple, 4 nights, budget EUR 600 (+40 premium window), "
          "value of time EUR 10/h, walk_ok")
    print(f"Candidates: {res['n_candidates']:,} listings   (engine time {elapsed:.1f}s)")
    print(f"Assumptions: detour x{p.detour_factor}, walk {p.walk_speed_kmh} km/h, transit "
          f"{p.transit_speed_kmh} km/h + {p.transit_wait_min} min wait, walk if <= {p.max_walk_km} km, "
          f"fare {eur(p.fare_per_trip_eur)}")

    print("\nDAYS (same for every listing):")
    for i, d in enumerate(res["days"], 1):
        print(f"  Day {i}: " + ", ".join(d["name"]))

    print("\nTOP 5 BY TOTAL TRIP COST")
    cols = ["id", "neighbourhood_cleansed", "price", "stay_cost", "transport_cost",
            "time_cost", "total_cost", "cash_cost", "travel_hours", "transit_legs"]
    print(res["top5"][cols].round(2).to_string(index=False))

    b, c, d = res["best"], res["cheapest"], res["comparison"]
    print("\nCOMPARISON CARD (best total vs cheapest nightly price)")
    print(f"  {'':16}{'cheapest':>14}{'best total':>14}{'difference':>14}")
    for k in ["price", "stay_cost", "transport_cost", "time_cost", "cash_cost", "total_cost",
              "travel_hours", "transit_legs"]:
        print(f"  {k:16}{c[k]:>14.2f}{b[k]:>14.2f}{d[k]:>+14.2f}")
    print(f"  cheapest: {c['listing_url']} ({c['neighbourhood_cleansed']})")
    print(f"  best:     {b['listing_url']} ({b['neighbourhood_cleansed']})")

    print("\nVERDICT:", res["verdict"]["text"])

    print("\nDAY-BY-DAY PLAN FOR THE BEST LISTING")
    for day in res["plan"]:
        print(f"  Day {day['day']}: " + " -> ".join(s["name"] for s in day["stops"]))
        for leg in day["legs"]:
            print(f"     {leg['from'][:28]:28} -> {leg['to'][:28]:28} {leg['mode']:8}"
                  f"{leg['distance_km']:5.2f} km {leg['hours'] * 60:5.0f} min  fare {leg['fare_per_person_eur']:.2f}")

    # Hand check: rebuild the best listing's total from the plan's legs + config only.
    legs = [leg for day in res["plan"] for leg in day["legs"]]
    hours = sum(leg["hours"] for leg in legs)
    n_transit = sum(leg["mode"] == "transit" for leg in legs)
    stay = b["price"] * inp.nights
    transport = n_transit * p.fare_per_trip_eur * inp.guests
    time_cost = hours * inp.value_of_time_eur_per_hour * inp.guests
    print("\nHAND CHECK (best listing)")
    print(f"  stay      = {b['price']:.2f} x {inp.nights} nights                = {eur(stay)}")
    print(f"  transport = {n_transit} transit legs x {p.fare_per_trip_eur} x {inp.guests} guests = {eur(transport)}")
    print(f"  time      = {hours:.3f} h x {inp.value_of_time_eur_per_hour} EUR/h x {inp.guests} guests = {eur(time_cost)}")
    print(f"  total     = {eur(stay + transport + time_cost)}   (engine: {eur(b['total_cost'])})")
    assert abs(stay + transport + time_cost - b["total_cost"]) < 0.01, "hand check failed"
    print("  OK: hand check matches the engine.")


if __name__ == "__main__":
    main()
