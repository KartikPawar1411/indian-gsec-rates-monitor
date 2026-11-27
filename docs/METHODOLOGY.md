# INR Rates Monitor — Methodology

## 1. What is calculated

| Block | Output | Source |
|---|---|---|
| Policy corridor | Repo, SDF (floor), MSF (ceiling) | RBI homepage "Current Rates"; MMO release |
| Overnight money market | Weighted-average rates and volumes of call, TREPS, basket and special repo; spreads to repo (bp); corridor position | CCIL money-market summary; RBI Money Market Operations |
| Liquidity | Net LAF injection/absorption, SDF and MSF usage, net durable liquidity | RBI MMO |
| Curve | NSS zero, par and 3-month forward curves; 2s10s, 5s10s, 10s30s, 2s5s10s fly, 1y1y, 5y5y | CCIL NSS parameters |
| Curve change | Day-over-day change by tenor (bp) | CCIL NSS, consecutive dates |
| Risk | Par-bond DV01 and modified duration by tenor | Derived from the curve |
| Market vs model | CCIL tenor-wise YTMs minus curve-implied yields (bp) | CCIL tenor-wise yields + NSS |
| G-Sec performance | Total-return index levels, period returns, 63-day vol, drawdown by maturity bucket | NSE G-Sec indices |

**Why it matters.** The overnight rate's position in the LAF corridor shows how RBI is
managing liquidity, the operating target of monetary policy. The curve's level, slope and
forwards show what the market prices for future policy and term premia. Residuals to the
fitted curve and SDL spreads are the starting point of relative-value analysis.

## 2. The CCIL NSS curve

CCIL publishes daily Nelson-Siegel-Svensson parameters for the sovereign zero curve:

```
z(m) = β0 + (β1+β2)·(1−e^{−m/τ1})/(m/τ1) − β2·e^{−m/τ1} + β3·[(1−e^{−m/τ2})/(m/τ2) − e^{−m/τ2}]
```

`z(0) = β0 + β1` (short end), `z(∞) = β0` (long end). β2 and β3 add humps near τ1 and τ2.

### Compounding convention: tested, not assumed

CCIL's website states the equation but not the compounding basis. The curve was priced against
CCIL's own tenor-wise benchmark yields on 26-Nov-2026: for each benchmark G-Sec, the bond is
priced on the curve under continuous, semi-annual and annual compounding, and the implied
semi-annual YTM is compared with CCIL's quoted YTM. Maturity dates are not in CCIL's table, so
each bond was tested at maturities of 1-Jan, 30-Jun and 31-Dec of its maturity year:

| Convention | RMSE, bonds > 5 years |
|---|---|
| Continuous | **5.8 bp** |
| Semi-annual | 12.5 bp |
| Annual | 24.6 bp |

The ranking is the same at every maturity assumption, so continuous compounding is used
throughout (`compounding="continuous"`, overridable). The diagnostic is reproducible with
`gsec_monitor.analytics.curves.compounding_diagnostic`.

### Derived curves

* Discount factor `DF(m) = exp(−z(m)·m)`.
* Par yield (semi-annual coupon): `c = 2·(1 − DF(T)) / Σ DF(t_i)` over coupon dates counted back
  from T. A bond paying `c` prices at 100 on the curve (unit-tested).
* Forward between t1 and t2: `f = ln(DF(t1)/DF(t2)) / (t2 − t1)`. The "3-month forward" curve is
  `f(t, t+0.25)`. 1y1y = f(1,2), 5y5y = f(5,10).
* Slopes and butterflies are on the **par** curve in bp: 2s10s = par10 − par2;
  fly 2s5s10s = 2·par5 − par2 − par10.
* DV01 of a par bond: central difference of price for ±1 bp in its own yield, per ₹100 face;
  modified duration = DV01 / price × 10⁴.

## 3. Market vs model residuals

Residual (bp) = market yield − curve-implied yield of the same instrument.

* **T-Bills** have exact maturities in the security name. The curve's zero rate is converted to
  the money-market basis assumed for CCIL T-Bill yields (`y = (e^{z·t} − 1)·365/d`). *Assumption:*
  CCIL's T-Bill "YTM" is the simple ACT/365 money-market yield. A bond-equivalent quote would
  change the residual by a few bp.
* **G-Secs**: CCIL shows only the maturity year, so the curve-implied YTM is computed for a
  30-June maturity, with error bars for 1-January and 31-December.
* **SDLs**: spread of the SDL's YTM over the curve-implied YTM of a G-Sec with the same coupon
  and maturity year. This is the state-credit and liquidity spread.

**Interpretation and limits.** A positive residual means the security yields more than the curve
implies: it is cheap to the curve. Residuals combine genuine relative value with liquidity
premia (on-the-run versus off-the-run), the instrument's weight in CCIL's fitting sample, the
maturity-date approximation and quoting conventions. On 26-Nov-2026 the curve sat 19–62 bp below T-Bills and ~24 bp (range 8–46 bp across the maturity year) below the 2028 benchmark
under every compounding convention. That is consistent with the
short end being under-weighted in the fit, or with T-Bill-specific supply and demand. It is
**not** a trade signal: execution faces NDS-OM bid-ask spreads, lot sizes, repo financing
costs and the risk that the curve, not the bond, moves.

## 4. Money market and corridor

* Spread to repo (bp) = (segment weighted-average rate − policy repo) × 100.
* Corridor position = (rate − SDF)/(MSF − SDF): 0 = floor, 1 = ceiling.
* Sign convention (RBI): net LAF > 0 means RBI injected liquidity (system deficit); < 0 means it
  absorbed (surplus). Net durable liquidity has its own as-of date (fortnightly lag) and is
  stored on that date, not on the release date.

Overnight rates trading below repo while SDF balances are large is the classic signature of
surplus liquidity. Rates near MSF with MSF borrowing indicate deficit. These are
descriptive readings; one day's print is noisy around tax dates, month-ends and reporting
Fridays.

## 5. G-Sec index performance

NSE G-Sec indices are total-return indices by maturity bucket (plus a clean-price 10-year
benchmark index). Period returns use trading-session counts (21 ≈ 1 month, 63 ≈ 3 months).
Volatility is annualised with the observed sessions per year. Drawdown is from the running
peak. The 15y+ ÷ 4-8y ratio compares long-end and belly total returns. It is
duration-*unadjusted*, so it mixes curve shape with the long end's higher duration in a rally or
sell-off.

## 6. Curve PCA (pending history)

Daily par-curve changes on a tenor grid would be decomposed by PCA into level, slope and
curvature factors (`curve_pca`, ≥ 60 daily changes required). CCIL's public page shows only
the two latest dates, so history accumulates with daily ingestion runs, or immediately if a
CCIL Excel export of the NSS parameter history is placed in
`data/raw/ccil/manual/inbox/ccil_zcyc__<name>.xlsx`. The dashboard states when the
sample is insufficient instead of fitting on two observations.

## 7. Weaknesses and failure modes

* The curve is CCIL's model, not a market observable. Its fitting sample and weights are not
  published, so residuals are relative to an external model.
* Snapshot sources (CCIL, RBI pages) give 1–2 days per fetch. Missing days stay missing and are
  never interpolated.
* Policy-rate history is only what was observed on retrieval dates. The homepage panel shows
  the rate in force, not the decision date.
* Money-market rates around quarter-end, advance-tax dates and RBI operations can move 20–40 bp
  for one day. Use multi-day context before inferring a regime change.

## 8. Carry and roll-down

For par bonds of maturity T (semi-annual coupon = par yield, priced at 100 today) held for
h = 3 months on an **unchanged** CCIL zero curve, financed overnight at the latest observed
TREPS rate (on or before the curve date; never back-filled from later dates):

```
P_h      = Σ CF_i · DF(t_i − h)               exact repricing on the same zero curve
total    = P_h / 100 − 1
accrual  = (1 + y_T/2)^{2h} − 1                return if the bond's own yield is unchanged
roll-down = total − accrual                    gain from ageing down a sloped curve
carry     = accrual − r_TREPS · h
breakeven = (carry + roll-down) / ModDur(T − h)   yield rise (bp) that wipes out the return
```

Roll-down is computed by repricing rather than from par yields: off coupon dates the par
curve carries a ~0.4 bp accrued-interest convention artefact which, multiplied by duration,
would create spurious roll-down (caught by the flat-curve unit test, where roll-down must be
exactly zero). Interpretation: ranks where on the curve duration is best paid if nothing moves;
not a forecast; ignores transaction costs and repo specialness.

## 9. RBI MPC event study

Events are parsed from RBI's own Governor's Statements (listing page
`Scripts/Annualpolicy.aspx`, current financial year): statement date, decision
(hike / cut / hold), size in bp, repo rate after the decision and stance. Wording that does not
match the documented sentence raises an error instead of being guessed; earlier statements
can be imported as saved pages (`rbi_mpc__<date>.html`).

Responses are NSE G-Sec index log returns (%) — CCIL curve history is too short. Constant-mean
model: estimation window [−60, −11] trading days, abnormal return AR = R − μ, CAR over
[−1, +1] (also [0, 0] and [0, +5]), t = CAR / (σ√L). Averages by decision type report a
cross-event t-statistic only with ≥ 3 events. Positive CAR = bond prices rose (yields fell).
The window mixes the decision with stance, guidance and same-day data: an association with
the announcement, not the causal effect of the rate change.

## 10. Credit spreads

* **CD (bank credit, short end)**: F-TRAC CD secondary-market watch (public page; trades are
  shown during market hours). Spread = CD money-market yield − CCIL zero rate expressed on the
  same money-market basis at the same residual maturity.
* **NCD / CP**: imported from an official file (`corp_yields__*.csv`). NCD spread = YTM − CCIL
  par yield at the residual maturity.
* **AAA PSU proxy**: NSE BHARAT Bond (target-maturity AAA PSU) index total return minus the
  NSE 4-8y G-Sec index total return, cumulative. A performance comparison, not a yield spread
  (carry, spread change and duration mismatch all contribute).

Spreads compensate for default risk, liquidity, taxation and supply; they are not default
probabilities.
