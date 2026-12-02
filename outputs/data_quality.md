# Data quality report: Inside Airbnb Lisbon

- Source: https://data.insideairbnb.com/portugal/lisbon/lisbon/2026-09-19/data/listings.csv.gz
- Snapshot date: 2026-09-19 (licence CC BY 4.0)
- Raw rows: 25,020; raw columns: 90
- Clean rows: 12,917 (51.6% of raw)
- Missing price in raw data: 11.9% (brief stop rule: > 30%, not triggered)

## What `price` means

- Data dictionary: *daily price in local currency; the $ sign is an export artifact*. The `price_quote_raw` JSON reports `currency: EUR` for 22,107 listings.
- The price comes from a quote for one specific stay date (`price_quote_checkin_date`), so it does not reflect seasonal variation.
- **Fees: not confirmed.** The quotes' line items never list an Airbnb service fee, list a cleaning fee only twice, and add taxes in about 1 in 12. That is consistent with fees being excluded *or* already built into the price; the data cannot tell which. So `price` is read as the nightly rate shown in the data, and the UI warns that checkout may cost more.

## Cleaning steps (in order)

| rule | rows removed | rows left |
|---|---|---|
| (start) | | 25,020 |
| missing price | 2,977 | 22,043 |
| missing coordinates | 0 | 22,043 |
| price < 20 EUR | 26 | 22,017 |
| price > 1000 EUR | 230 | 21,787 |
| fewer than 1 review(s) | 2,266 | 19,521 |
| availability_365 < 1 | 55 | 19,466 |
| outside municipality ['Lisboa'] | 5,975 | 13,491 |
| price quoted for a stay of >= 28 nights | 441 | 13,050 |
| room type in ['Shared room'] | 51 | 12,999 |
| hostel, dorm or bunk-bed room | 82 | 12,917 |

Price range 20-1000 EUR is an **assumption** (see config.yaml).

## Missing values in the kept columns (raw data, %)

| column | % missing |
|---|---|
| id | 0.0 |
| name | 0.0 |
| listing_url | 0.0 |
| latitude | 0.0 |
| longitude | 0.0 |
| neighbourhood_cleansed | 0.0 |
| neighbourhood_group_cleansed | 0.0 |
| property_type | 0.0 |
| room_type | 0.0 |
| accommodates | 0.0 |
| bedrooms | 0.2 |
| price | 11.9 |
| review_scores_rating | 11.3 |
| number_of_reviews | 0.0 |
| availability_365 | 0.0 |
| minimum_nights | 0.2 |
| maximum_nights | 0.2 |

## Price distribution: raw (parsed, before range filter)

| stat | EUR/night |
|---|---|
| count | 22,043 |
| mean | 195 |
| min | 14 |
| p1 | 32 |
| p5 | 50 |
| p25 | 97 |
| p50 | 140 |
| p75 | 207 |
| p95 | 441 |
| p99 | 1017 |
| max | 13611 |

Outliers: 26 listings below 20 EUR, 230 above 1000 EUR, 57 above 2000 EUR.

## Price distribution: clean

| stat | EUR/night |
|---|---|
| count | 12,917 |
| mean | 170 |
| min | 21 |
| p1 | 40 |
| p5 | 55 |
| p25 | 104 |
| p50 | 144 |
| p75 | 205 |
| p95 | 367 |
| p99 | 596 |
| max | 1000 |

## Clean listings by room type

| room_type | listings | median EUR/night |
|---|---|---|
| Entire home/apt | 10,346 | 162 |
| Hotel room | 46 | 158 |
| Private room | 2,525 | 72 |

## Listings by municipality before the municipality filter

The Inside Airbnb 'Lisbon' file covers the whole metropolitan area, not only the city. Team decision: keep only ['Lisboa'].

| municipality | listings |
|---|---|
| Lisboa | 12,917 |
| Cascais | 1,768 |
| Sintra | 1,247 |
| Mafra | 961 |
| Lourinhã | 365 |
| Oeiras | 350 |
| Torres Vedras | 343 |
| Loures | 223 |
| Amadora | 185 |
| Odivelas | 115 |
| Alenquer | 87 |
| Vila Franca de Xira | 58 |
| Cadaval | 50 |
| Sobral de Monte Agraço | 21 |
| Arruda dos Vinhos | 11 |
| Azambuja | 7 |

Municipality names shown with their official spelling (ANMP list, `data/lisbon_municipalities.csv`); the export drops accented letters.

## Accommodates (clean)

| accommodates | listings |
|---|---|
| 1 | 471 |
| 2 | 4,662 |
| 3 | 1,251 |
| 4 | 3,698 |
| 5 | 694 |
| 6 | 1,335 |
| 7 | 168 |
| 8 | 294 |
| 9 | 60 |
| 10 | 122 |
| 11 | 15 |
| 12 | 45 |
| 13 | 12 |
| 14 | 25 |
| 15 | 6 |
| 16 | 59 |
