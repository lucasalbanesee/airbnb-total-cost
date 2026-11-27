"""Tests for the neighbourhood-name repair in src/load_data.py."""
import pandas as pd
import pytest

from src.load_data import fix_neighbourhood_names, load_config, municipality_names, without_accents

CFG = load_config()


def test_without_accents_mimics_the_damage():
    assert without_accents("Alcântara") == "Alcntara"
    assert without_accents("São Domingos de Benfica") == "So Domingos de Benfica"


def test_damaged_names_are_restored_and_good_ones_kept():
    df = pd.DataFrame({"neighbourhood_cleansed": ["Belm", "Parque das Naes", "Arroios"]})
    fixed, renamed = fix_neighbourhood_names(df, CFG)
    assert fixed["neighbourhood_cleansed"].tolist() == ["Belém", "Parque das Nações", "Arroios"]
    assert renamed == {"Belm": "Belém", "Parque das Naes": "Parque das Nações"}


def test_unknown_name_stops_the_cleaning():
    with pytest.raises(AssertionError):
        fix_neighbourhood_names(pd.DataFrame({"neighbourhood_cleansed": ["Cascais"]}), CFG)


def test_municipality_names_restored_ignoring_case():
    found = ["Lourinh", "Sobral De Monte Agrao", "Vila Franca De Xira", "Lisboa"]
    assert municipality_names(found, CFG) == {
        "Lourinh": "Lourinhã", "Sobral De Monte Agrao": "Sobral de Monte Agraço",
        "Vila Franca De Xira": "Vila Franca de Xira", "Lisboa": "Lisboa"}


def test_every_municipality_in_the_raw_file_is_matched():
    raw = pd.read_csv(CFG["data"]["raw_path"], usecols=["neighbourhood_group_cleansed"], encoding="utf-8")
    found = raw["neighbourhood_group_cleansed"].unique()
    assert len(municipality_names(found, CFG)) == len(found) == 16


def test_hostel_title_regex_whole_words_only():
    import re
    rx = re.compile(CFG["cleaning"]["hostel_title_words_regex"], re.IGNORECASE)
    for title in ["Yes! Lisbon Hostel 6 Bed Mixed Dorm", "Twin Room: Bunk Bed", "14 Bunkbed - twin",
                  "Quarto em Beliche com WC"]:
        assert rx.search(title), title
    for title in ["Dormir no veleiro Anand", "Dormida em barco", "Design 3-Bed in Alvalade"]:
        assert not rx.search(title), title


def test_clean_file_has_no_hostel_or_bunk_rooms_but_keeps_entire_homes():
    clean = pd.read_csv("data/processed/listings_clean.csv", encoding="utf-8")
    rooms = clean[clean["room_type"] != "Entire home/apt"]
    assert not rooms["property_type"].str.contains("hostel", case=False, na=False).any()
    assert not rooms["name"].str.contains(CFG["cleaning"]["hostel_title_words_regex"],
                                          case=False, regex=True, na=False).any()
    assert clean["name"].str.contains("Dormir no veleiro", regex=False).any()  # boat kept


def test_clean_file_has_only_official_parishes():
    clean = pd.read_csv("data/processed/listings_clean.csv", encoding="utf-8")
    official = set(pd.read_csv(CFG["data"]["parishes_path"], encoding="utf-8")["parish"])
    assert set(clean["neighbourhood_cleansed"]) <= official
