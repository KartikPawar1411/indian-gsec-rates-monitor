# INR Rates Monitor — Data dictionary

## Input series (store `observations`, latest vintage)

| Series id | Description | Unit | Frequency | Source |
|---|---|---|---|---|
| `CCIL.ZCYC.BETA0..BETA3` | NSS β parameters | % | daily (2 dates per page) | ccilindia.com/zcyc-parameters |
| `CCIL.ZCYC.TAU1`, `TAU2` | NSS τ parameters | years | daily | same |
| `CCIL.YTM.{TBILL,GSEC,SDL}.<bucket>` | Tenor-wise indicative YTM; attributes: security, coupon, maturity date (T-Bills) or year | % | daily | ccilindia.com/tenorwise-indicative-yields |
| `CCIL.MM.<segment>.{WAVG,OPEN,HIGH,LOW,LAST}` | Call / TREP / Basket repo / Special repo rates | % | daily | ccilindia.com money-market summary |
| `CCIL.MM.<segment>.VOLUME` | traded volume | ₹ crore | daily | same |
| `RBI.POLICY.{REPO,SDF,MSF,BANK_RATE,FIXED_REVERSE_REPO}` | rate in force on retrieval date | % | per run | rbi.org.in "Current Rates" |
| `RBI.MMO.<segment>.{WAVG,VOLUME,LOW,HIGH}` | overnight segments (OVERNIGHT_TOTAL, CALL, TREPS, MARKET_REPO, CORP_BOND_REPO) | %, ₹ crore | daily | RBI Money Market Operations release |
| `RBI.MMO.{SDF,MSF}.{RATE,AMOUNT}` | standing facilities | %, ₹ crore | daily | same |
| `RBI.MMO.NET_LIQ_TODAY`, `NET_LIQ_TOTAL` | net liquidity injected (+) / absorbed (−) | ₹ crore | daily | same |
| `RBI.MMO.NET_DURABLE_LIQUIDITY` | surplus (+)/deficit (−), dated at its own as-of date | ₹ crore | fortnightly | same |
| `NSE.IDX.<G-Sec index>.CLOSE` | NSE G-Sec total-return / clean-price index | index points | daily | NSE ind_close_all |

Provenance columns on every observation: `source, source_file (SHA-256), published_at,
retrieved_at, status, unit, currency, methodology_version, vintage, attributes`.

## Derived outputs

| Dataset | Column | Unit | Definition |
|---|---|---|---|
| `curve_grid` | `zero_pct` | % cont. comp. | NSS zero rate on 0.25-year grid |
| | `par_pct` | % s.a. coupon | par yield |
| | `fwd3m_pct` | % cont. comp. | forward from t to t + 0.25y |
| `shape` | `par_{2,5,10,30}y_pct` | % | par yields |
| | `slope_2s10s_bp`, `slope_5s10s_bp`, `slope_10s30s_bp` | bp | par-curve slopes |
| | `fly_2s5s10s_bp` | bp | 2·par5 − par2 − par10 |
| | `fwd_1y1y_pct`, `fwd_5y5y_pct` | % cont. comp. | forward rates |
| `curve_change` | `zero_change_bp`, `par_change_bp` | bp | latest − previous NSS date |
| `par_risk` | `dv01_per_100` | ₹ per ₹100 face per bp | par-bond DV01 |
| | `modified_duration` | years | DV01/price × 10⁴ |
| `market_vs_model` | `market_ytm_pct`, `model_ytm_pct` | % | CCIL quote vs curve-implied yield |
| | `residual_bp` (`_lo`, `_hi`) | bp | market − model; G-Sec range over maturity within the year |
| | `basis` | text | yield basis / approximation used |
| `money_market` | segment columns | % | weighted-average rates |
| | `<segment> − repo (bp)` | bp | spread to policy repo |
| | `treps_corridor_position` | 0–1 | (TREPS − SDF)/(MSF − SDF) |
| | `net_laf_inr_cr`, `sdf_inr_cr`, `msf_inr_cr`, `durable_liquidity_inr_cr` | ₹ crore | liquidity |
| `gsec_stats` | `ret_1m/3m/6m/ytd/1y_pct` | % | total return over 21/63/126/YTD/250 sessions |
| | `vol_63d_pct` | % p.a. | 63-session vol, observed annualisation |
| | `max_drawdown_pct` | % | worst peak-to-trough in the window |

## Exported dataset: `data/processed/exports/risk_free_curve.parquet` (+ `.csv`)

Written by every `scripts/build_reports.py` run. A documented data contract for downstream
projects (e.g. `nifty-options-volatility-lab` reads it if configured). Consumers read the
file; they never import this package.

| Column | Unit | Definition |
|---|---|---|
| `date` | date | CCIL NSS curve date |
| `tenor_years` | years (ACT/365) | 0.0833, 0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 20, 30 |
| `zero_pct` | % p.a., continuously compounded | NSS zero rate |
| `discount_factor` | — | `exp(−zero_pct/100 · tenor_years)` |
| `compounding` | text | always `continuous` (empirically validated, docs/METHODOLOGY.md) |
| `curve_model` | text | `CCIL NSS` |
| `source` | text | source label of the underlying observations (`CCIL` for real data) |

## Policy events, carry and credit outputs

| Dataset / series | Column | Unit | Definition |
|---|---|---|---|
| `RBI.MPC.REPO_AFTER` | value | % | repo rate after the MPC decision (attributes: decision, stance, url) |
| `RBI.MPC.CHANGE_BP` | value | bp | change at the decision (0 for holds) |
| `mpc_events` | statement_date, decision, change_bp, repo_after_pct, stance, source_url | | one row per Governor's Statement |
| `event_cars` | car_pct, t_stat, day0_return_pct, est_mean_pct, est_sd_pct | %, — | per event × index, window [−1,+1] |
| `event_avg` | avg_car_pct, sd_car_pct, n_events, se, t_stat | %, — | by decision type; t only if n ≥ 3 |
| `event_windows` | window | text | CARs for [0,0], [−1,+1], [0,+5] |
| `carry` | carry_bp, rolldown_bp, total_bp | bp of price | 3-month horizon, unchanged curve |
| | breakeven_yield_rise_bp | bp of yield | total / ModDur(T − h) |
| | funding_pct, funding_source | %, text | overnight rate used and its source/date |
| `credit_cd_ftrac` (panel) | isin, issuer, maturity_date, residual_days, trades, value_inr_cr, ytm_pct | | F-TRAC CD trades |
| `credit_corp_manual` (panel) | date, isin, issuer, instrument, rating, maturity_date, ytm_pct | | imported official file |
| `credit_spreads` | curve_yield_pct, spread_bp | %, bp | quote vs CCIL curve, same date |
| `credit_buckets` | median, min, max, count | bp | by instrument × residual-maturity bucket |
| `bharat_vs_gsec` | excess_pp | pp | cumulative total-return difference |
