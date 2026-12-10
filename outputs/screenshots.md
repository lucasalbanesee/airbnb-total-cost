# Screenshots and demo script (deadline: 7 December 2026)

Numbers below match the current data and settings (refreshed 2026-12-02: 12,917 clean listings,
one area per day, hostel/bunk-bed rooms removed, host minimum and maximum nights applied, groups
of 3+ matched only with entire homes). If anything in `config.yaml` or the data changes, re-run
`python -m src.experiment` and compare with `outputs/worked_examples.md` before taking screenshots.

Start the app from the project folder: `streamlit run app.py` (opens http://localhost:8501).
No API key is needed. If you set one, the "Why these listings?" text is reworded by Claude, so
screenshots taken with and without a key differ only in that section.

Browser zoom 90% and a wide window. The map has a switch: total trip cost (default) / nightly price.

## Screenshots to take

Examples A and B are the **same couple**; only the value of time differs (€20/h vs €10/h).

| # | What | Inputs (type exactly this) | Check before you capture |
|---|---|---|---|
| 1 | Inputs form | Nothing yet | The full form, budget empty |
| 2 | Follow-up question | Budget **600**, everything else empty → "Find my best stay" | "Quick question 1" with 4 buttons (Culture, Viewpoints, Nightlife, Beaches / river) and the free-text box |
| 3 | Typed answer | Same as 2. On question 1 type **I want to see museums and old castles** → Enter; then click **€10** and **Walking is fine** | Results page shows "Culture (you typed … matched by keywords)" |
| 4 | **Pricier stay wins** (Example A) | Start over. Nights **4**, guests **2**, budget **600**, interests **Culture + Viewpoints**, value of time **20**, walking **Walking is fine** → "Find my best stay" | **6,806 listings** fit; green verdict; card: cheapest €26.00/night (Avenidas Novas) vs best €36.50/night (Graça), **total €367.99 vs €339.54 (−€28.45)**, cash **+€31.68**, travel **5.83 h vs 4.32 h**, transit trips **9 vs 6** |
| 5 | Top 5 + "Why these listings?" | Same as 4, scroll down | Rank 1 "Cosy Room in Graça (Lisbon Downtown)" · São Vicente; its paragraph ends "total €28.45 less" |
| 6 | Map | Same as 4, scroll down; take one with each colouring | Map with legend, coloured by total cost and by nightly price; the two compared listings ringed (Avenidas Novas and São Vicente) |
| 7 | Day-by-day plan | Same as 4, open **Day 3** | Days: 1 Belém (Jerónimos, Torre, Padrão, MAAT) · 2 Senhora do Monte, São Pedro de Alcântara, Santa Justa · 3 Praça do Comércio, Castelo, Sé, Santa Luzia · 4 Free day: into the city centre; legs table with walk/transit, km, minutes, fares |
| 8 | **Cheaper stay wins** (Example B) | "Start over", same inputs as 4 but value of time **10** | **6,806 listings** fit; blue verdict "Stay with the cheaper listing…"; cheapest = best = "Quarto Duplo Avenidas Novas", €26.00/night, **total €251.48**; rank 2 "Lisbon metro room 6" €30.00/night, total €252.20 |
| 9 | "How this is calculated" | Same as 8, open the expander at the bottom | Formulas incl. "the host allows a 4-night stay (minimum and maximum nights)", the fee warning, assumptions, sources, limitations |
| 10 | Persona chart | Not in the app: `outputs/persona_breakeven.png` | Five panels; break-even friends €7.2/h, older couple €9.6/h, couple €10.5/h, family €16.1/h, backpacker €24.7/h |

## Demo script (about 3 minutes)

1. **Problem (15 s):** "Airbnb sorts by nightly price. But where you stay changes how much you
   spend on transport and how much time you lose. We rank by the total cost of the trip."
2. **Example A (60 s):** screenshots 4 → 5 → 6. "A couple, four nights, who value an hour of their
   time at €20. A room in Graça costs €10.50 a night more than the cheapest one in Avenidas Novas,
   but it saves three transit trips and an hour and a half of travelling, so the trip costs €28.45 less in
   total. Note the honesty: in cash they pay €31.68 more; the saving is their time." Show both
   maps: the cheapest listings on the left are not the best deals on the right.
3. **Example B (40 s):** screenshot 8. "Same couple, same trip, but their time is worth the default
   €10 an hour. Now the app tells them to stay with the cheapest room. The next one saves about 45
   minutes of travel but costs €16 more in cash, so it is €0.73 worse overall. It does not push the
   expensive one."
4. **Method (30 s):** screenshots 7 and 9. "Every number can be checked by hand: formulas and
   assumptions are on the page."
5. **Result (35 s):** screenshot 10. "We swept the value of time from €0 to €30 an hour for five
   simulated travellers. A better location starts paying off at about €7 an hour for a group of
   friends, about €10 for the older couple and the couple, €16 for the family and €25 for a solo
   backpacker. At €0 the cheapest stay wins for everyone. So location pays off once your time is
   worth more than your break-even, and that point differs a lot between travellers. These are
   simulated profiles, not real users."

## Caveats to say out loud if asked
- Distances are straight lines × 1.3, not real routes; Lisbon's hills are not modelled.
- Not confirmed whether prices include Airbnb's service and cleaning fees (checkout may cost
  more); each price is one quote on one date, mostly September–October 2026.
- Snapshot data: a listing shown may not be available on your dates.
- Value of time is personal; that is why we show the break-even instead of one answer.
- Groups of 3+ only see entire homes, because a room listing's price may cover a single room.
- Days are grouped by area (≤ 2 km from the day's centre, an assumption); the persona results
  depend on this and on the speeds, fare and detour factor in `config.yaml`.
