"""One-off helper: look up sight coordinates in OpenStreetMap (Nominatim) so every
lat/lon in data/sights.csv has a traceable OSM element. Run once; results are saved to
data/processed/sights_osm_lookup.csv and copied by hand into data/sights.csv after checking.

    python -m src.geocode_sights

Nominatim usage policy: max 1 request/second and an identifying User-Agent.
"""
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent

# (sight_id, search query). Queries are names as they appear in OSM.
QUERIES = [
    ("praca_comercio", "Praça do Comércio, Lisboa"),
    ("castelo_sao_jorge", "Castelo de São Jorge, Lisboa"),
    ("se_lisboa", "Sé de Lisboa"),
    ("miradouro_santa_luzia", "Miradouro de Santa Luzia, Lisboa"),
    ("miradouro_senhora_monte", "Miradouro da Senhora do Monte, Lisboa"),
    ("miradouro_sao_pedro_alcantara", "Miradouro de São Pedro de Alcântara, Lisboa"),
    ("elevador_santa_justa", "Elevador de Santa Justa, Lisboa"),
    ("mosteiro_jeronimos", "Mosteiro dos Jerónimos, Lisboa"),
    ("torre_belem", "Torre de Belém, Lisboa"),
    ("padrao_descobrimentos", "Padrão dos Descobrimentos, Lisboa"),
    ("maat", "MAAT, Lisboa"),
    ("lx_factory", "LX Factory, Lisboa"),
    ("mercado_ribeira", "Mercado da Ribeira, Lisboa"),
    ("mercado_campo_ourique", "Mercado de Campo de Ourique, Lisboa"),
    ("rua_nova_carvalho", "Rua Nova do Carvalho, Lisboa"),
    ("bairro_alto", "Bairro Alto, Lisboa"),
    ("ribeira_das_naus", "Ribeira das Naus, Lisboa"),
    ("jardim_garcia_orta", "Jardim Garcia de Orta, Lisboa"),
    ("museu_gulbenkian", "Museu Calouste Gulbenkian, Lisboa"),
    ("feira_da_ladra", "Feira da Ladra, Lisboa"),
]


def lookup(query: str) -> dict:
    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": query, "format": "jsonv2", "limit": 1},
        headers={"User-Agent": "airbnb-total-cost-student-prototype/0.1"},
        timeout=20,
    )
    r.raise_for_status()
    hits = r.json()
    if not hits:
        return {"lat": None, "lon": None, "osm_url": None, "osm_display_name": "NOT FOUND"}
    h = hits[0]
    return {
        "lat": round(float(h["lat"]), 6),
        "lon": round(float(h["lon"]), 6),
        "osm_url": f"https://www.openstreetmap.org/{h['osm_type']}/{h['osm_id']}",
        "osm_display_name": h["display_name"],
    }


def main():
    rows = []
    for sight_id, q in QUERIES:
        rows.append({"sight_id": sight_id, "query": q, **lookup(q)})
        time.sleep(1.1)  # respect Nominatim's 1 request/second limit
    out = ROOT / "data" / "processed" / "sights_osm_lookup.csv"
    pd.DataFrame(rows).to_csv(out, index=False, encoding="utf-8")
    print(pd.DataFrame(rows)[["sight_id", "lat", "lon", "osm_url"]].to_string())


if __name__ == "__main__":
    main()
