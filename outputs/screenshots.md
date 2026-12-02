# Screenshots and demo script (deadline: 7 December 2026)

Numbers below match the current data and settings (refreshed 2026-12-02: 12,917 clean listings,
one area per day, hostel/bunk-bed rooms removed, host minimum and maximum nights applied, groups
of 3+ matched only with entire homes). If anything in `config.yaml` or the data changes, re-run
`python -m src.experiment` and compare with `outputs/worked_examples.md` before taking screenshots.

Start the app from the project folder: `streamlit run app.py` (opens http://localhost:8501).
No API key is needed. If you set one, the "Why these listings?" text is reworded by Claude, so
screenshots taken with and without a key differ only in that section.

Browser zoom 90% and a wide window make the two maps fit side by side.

## Screenshots to take

Examples A and B are the **same couple**; only the value of time differs (€20/h vs €10/h).

| # | What | Inputs (type exactly this) | Check before you capture |
|---|---|---|---|
| 1 | Inputs form | Nothing yet | The full form, budget empty |
| 2 | Follow-up question | Budget **600**, everything else empty → "Find my best stay" | "Quick question 1" with 4 buttons (Culture, Viewpoints, Nightlife, Beaches / river) and the free-text box |
| 3 | Typed answer | Same as 2. On question 1 type **I want to see museums and old castles** → Enter; then click **€10** and **Walking is fine** | Results page shows "Culture (you typed … matched by keywords)" |
| 4 | **Pricier stay wins** (Example A) | Start over. Nights **4**, guests **2**, budget **600**, interests **Culture + Viewpoints**, value of time **20**, walking **Walking is fine** → "Find my best stay" | **6,806 listings** fit; green verdict; card: cheapest €26.00/night (Avenidas Novas) vs best €36.50/night (Graça), **total €319.62 vs €312.55 (−€7.08)**, cash **+€31.68**, travel **4.79 h vs 3.82 h**, transit trips **7 vs 4** |
| 5 | Top 5 + "Why these listings?" | Same as 4, scroll down | Rank 1 "Cosy Room in Graça (Lisbon Downtown)" · São Vicente; its paragraph ends "total €7.08 less" |
| 6 | Two maps | Same as 4, scroll down | Both maps with legends; the two compared listings ringed (Avenidas Novas and São Vicente) |
| 7 | Day-by-day plan | Same as 4, open **Day 3** | Days: 1 Belém (Jerónimos, Torre, Padrão, MAAT) · 2 Senhora do Monte, São Pedro de Alcântara, Santa Justa · 3 Praça do Comércio, Castelo, Sé, Santa Luzia; legs table with walk/transit, km, minutes, fares |
| 8 | **Cheaper stay wins** (Example B) | "Start over", same inputs as 4 but value of time **10** | **6,806 listings** fit; blue verdict "Stay with the cheaper listing…"; cheapest = best = "Quarto Duplo Avenidas Novas", €26.00/night, **total €223.85**; rank 2 "Lisbon metro room 6" €30.00/night, total €230.39 |
| 9 | "How this is calculated" | Same as 8, open the expander at the bottom | Formulas incl. "the host allows a 4-night stay (minimum and maximum nights)", the fee warning, assumptions, sources, limitations |
| 10 | Persona chart | Not in the app: `outputs/persona_breakeven.png` | Five panels; break-even friends €7.2/h, couple €16.4/h, backpacker €24.7/h; family and older couple "cheapest stay wins up to €30/h" |

## Demo script (about 3 minutes)

1. **Problem (15 s):** "Airbnb sorts by nightly price. But where you stay changes how much you
   spend on transport and how much time you lose. We rank by the total cost of the trip."
2. **Example A (60 s):** screenshots 4 → 5 → 6. "A couple, four nights, who value an hour of their
   time at €20. A room in Graça costs €10.50 a night more than the cheapest one in Avenidas Novas,
   but it saves three transit trips and an hour of travelling, so the trip costs €7.08 less in
   total. Note the honesty: in cash they pay €31.68 more; the saving is their time." Show both
   maps: the cheapest listings on the left are not the best deals on the right.
3. **Example B (40 s):** screenshot 8. "Same couple, same trip, but their time is worth the default
   €10 an hour. Now the app tells them to stay with the cheapest room. The next one saves half an
   hour of travel but costs €16 more, so it is €6.54 worse overall. It does not push the
   expensive one."
4. **Method (30 s):** screenshots 7 and 9. "Every number can be checked by hand: formulas and
   assumptions are on the page."
5. **Result (35 s):** screenshot 10. "We swept the value of time from €0 to €30 an hour for five
   simulated travellers. A better location starts paying off at about €7 an hour for a group of
   friends, €16 for a couple and €25 for a solo backpacker. For the family and the older couple
   the cheaper stay always won. At €0 the cheapest stay wins for everyone. So location matters
   for some trips, not all. These are simulated profiles, not real users."

## Caveats to say out loud if asked
- Distances are straight lines × 1.3, not real routes; Lisbon's hills are not modelled.
- Not confirmed whether prices include Airbnb's service and cleaning fees (checkout may cost
  more); each price is one quote on one date, mostly September–October 2026.
- Snapshot data: a listing shown may not be available on your dates.
- Value of time is personal; that is why we show the break-even instead of one answer.
- Groups of 3+ only see entire homes, because a room listing's price may cover a single room.
- Days are grouped by area (≤ 2 km from the day's centre, an assumption); the persona results
  depend on this and on the speeds, fare and detour factor in `config.yaml`.
