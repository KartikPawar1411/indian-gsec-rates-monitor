# INR Rates — research note (27 November 2026)

*Generated 27-Nov-2026 21:45 IST by `scripts/build_reports.py` from official data. All
figures are measured, not forecast.*

**Coverage.** CCIL NSS parameters for 2 dates (26-Nov-2026 →
27-Nov-2026); CCIL tenor-wise yields and money market, RBI policy rates and Money Market
Operations (snapshot feeds: history accumulates per run); NSE G-Sec indices for
470 sessions.

## Policy corridor and overnight money market

* (27-Nov) Repo 5.50% (SDF 5.25%, MSF 5.75%). CCIL TREPS weighted
  average 5.7312% (+23.1 bp vs repo); call money
  5.7379% (+23.8 bp).
* On 27-Nov overnight rates cleared above repo; RBI was a net injector of ₹47,641 crore through the LAF (as of 26-Nov), while ₹142,009 crore was parked in the SDF and durable liquidity was in surplus of ₹702,107 crore (as of 31-Oct). Overnight tightness alongside a durable surplus points to uneven distribution of liquidity across banks rather than a structural deficit (single-day observation, not a regime call).
* Repo basis for 27-Nov: RBI homepage (observed).

## Curve

![curve](../reports/charts/curve.png)

* Par yields: 2y 6.614%, 5y 7.107%, 10y 7.364%,
  30y 7.766%. Slopes: 2s10s +75.0 bp, 10s30s
  +40.2 bp; 2s5s10s fly +23.6 bp.
* Forwards: 1y1y 6.927%, 5y5y 7.601% (continuously
  compounded). The curve is upward sloping
  between 2y and 10y.
* Day-on-day (26-Nov → 27-Nov) the par curve moved +0.7 bp at 2y, +5.1 bp at 10y and +5.4 bp at 30y.

## Market vs curve

![residuals](../reports/charts/residuals.png)

* T-Bills trade 20 to 62 bp above the
  curve-implied money-market yield; benchmark G-Secs beyond 5 years sit within
  7.1 bp of the curve (maturity-within-year uncertainty
  ±2.0 bp).
* SDL spreads to the curve-implied G-Sec yield: 10Y 59 bp, 15Y 53 bp, 5Y 60 bp.
* Interpretation: the short-end gap says the CCIL curve is anchored on bonds, not on
  T-Bills. It is not evidence that bills are cheap enough to trade after bid-ask spreads and
  repo financing costs.

## G-Sec index performance (total return, %)

| Index | 3M | YTD | 1Y | Vol 63d (% p.a.) | Max drawdown |
|---|---|---|---|---|---|
| Nifty 4-8 yr G-Sec Index | -0.67 | 3.04 | 3.35 | 2.71 | -2.30 |
| Nifty 8-13 yr G-Sec | -1.02 | 1.80 | 2.08 | 4.08 | -3.40 |
| Nifty 11-15 yr G-Sec Index | -1.08 | 3.27 | 3.37 | 4.64 | -3.54 |
| Nifty 15 yr and above G-Sec Index | -1.53 | 0.71 | 1.62 | 5.52 | -6.62 |
| Nifty Composite G-sec Index | -1.04 | 2.01 | 2.39 | 4.20 | -3.47 |
| Nifty 10 yr Benchmark G-Sec | -1.10 | 1.18 | 1.26 | 4.18 | -3.45 |
| Nifty 10 yr Benchmark G-Sec (Clean Price) | -2.87 | -4.94 | -5.56 | 4.30 | -9.46 |

![gsec](../reports/charts/gsec_indices.png)

## Risks and caveats

* Snapshot-based money-market and curve history is short: one day's print around tax dates or
  month-end can move overnight rates 20–40 bp.
* The NSS curve is CCIL's model. Residuals mix relative value, liquidity premia, fitting
  weights and the maturity-date approximation (CCIL lists only the maturity year).
* T-Bill residuals assume CCIL quotes T-Bills on a simple ACT/365 money-market basis.
* Curve PCA is withheld until ≥ 60 daily changes are available.

## Carry and roll-down (3 months, unchanged curve)

Funding 5.7312% (CCIL.MM.TREP.WAVG (27-Nov-2026)).

| Tenor | Par yield % | Carry bp | Roll-down bp | Total bp | Breakeven bp |
|---|---|---|---|---|---|
| 1y | 6.210 | 10.8 | 10.2 | 20.9 | 29.4 |
| 2y | 6.614 | 20.7 | 13.6 | 34.4 | 21.4 |
| 3y | 6.856 | 26.7 | 12.6 | 39.3 | 16.2 |
| 5y | 7.107 | 32.8 | 9.0 | 41.8 | 10.7 |
| 7y | 7.235 | 36.0 | 7.3 | 43.3 | 8.4 |
| 10y | 7.364 | 39.2 | 7.1 | 46.2 | 6.8 |
| 14y | 7.500 | 42.5 | 7.0 | 49.5 | 5.9 |
| 20y | 7.646 | 46.1 | 5.4 | 51.4 | 5.2 |
| 30y | 7.766 | 49.0 | 2.5 | 51.6 | 4.6 |

The best cushion against a parallel sell-off is at 1y
(29.4 bp of yield rise before the 3-month return is lost);
short tenors earn the most roll-down relative to duration because the curve is steepest there.
Assumes the curve does not move; not a forecast.

## RBI MPC decisions and the G-Sec market

Decisions parsed from RBI Governor's Statements: 08-Apr-2026 hold at 5.25%; 05-Jun-2026 hold at 5.25%; 05-Aug-2026 hold at 5.25%; 07-Oct-2026 hike +25 bp to 5.50%.

Cumulative abnormal return of the NSE 10-year benchmark G-Sec (clean price) index over
[−1, +1] trading days (positive = yields fell):

* hike: average CAR -0.37% over 1 event(s) (t withheld: fewer than 3 events)
* hold: average CAR +0.54% over 3 event(s), t = 9.81

Association with the announcement (decision, stance and guidance together), four events.

## AAA PSU credit (NSE BHARAT Bond indices)

Cumulative total-return difference since 16-Jan-2025: April 2033 vs Nifty 4-8 yr G-Sec Index: -2.51 pp; April 2031 vs Nifty 4-8 yr G-Sec Index: -0.57 pp.
Total-return comparison, not a yield spread (duration mismatch and carry contribute).
