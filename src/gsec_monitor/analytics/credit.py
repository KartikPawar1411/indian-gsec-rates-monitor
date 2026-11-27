"""Credit spreads over the CCIL sovereign curve.

Yield spread (bp) of a credit instrument with residual maturity t, measured on the same date:

    money-market instruments (CD, CP):  spread = y_MM − y_MM^{G-Sec}(t)
        y_MM^{G-Sec}(t) = (exp(z(t)·t) − 1) · 365/d    (CCIL NSS zero rate on the same basis)
    bonds (NCD):                         spread = YTM − par_yield^{G-Sec}(t)

Spreads compensate for default risk, liquidity, taxation and supply; they are not default
probabilities. CD yields are bank credit at the short end; NCD spreads come only from files the
user imports from an official source.

``relative_performance`` compares NSE BHARAT Bond (AAA PSU target-maturity) indices with a
duration-similar G-Sec index. It is a *total-return* comparison, not a yield spread: carry,
spread change and duration mismatch all contribute.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from gsec_monitor.analytics import curves as C


def spreads_to_curve(quotes: pd.DataFrame, params: pd.DataFrame) -> pd.DataFrame:
    """Spread (bp) of each quote to the CCIL curve of the same date (missing curve → NaN)."""
    if quotes.empty:
        return quotes.assign(curve_yield_pct=np.nan, spread_bp=np.nan)
    pidx = {pd.Timestamp(d).date(): C.NSSParams.from_mapping(r) for d, r in params.iterrows()}
    out = []
    for q in quotes.itertuples(index=False):
        p = pidx.get(q.date)
        t = q.residual_days / 365
        if p is None or not np.isfinite(t) or t <= 0:
            out.append(np.nan)
            continue
        if str(q.instrument).upper() in {"CD", "CP"}:
            z = float(C.nss_zero([t], p)[0])
            g = (np.exp(z / 100 * t) - 1) * 365 / q.residual_days * 100
        else:
            g = float(C.par_yield([t], p)[0])
        out.append(g)
    res = quotes.copy()
    res["curve_yield_pct"] = out
    res["spread_bp"] = (res["ytm_pct"] - res["curve_yield_pct"]) * 100
    return res


def bucket_spreads(spreads: pd.DataFrame) -> pd.DataFrame:
    """Median / count of spreads by instrument and residual-maturity bucket."""
    if spreads.empty or spreads["spread_bp"].isna().all():
        return pd.DataFrame()
    b = pd.cut(
        spreads["residual_days"],
        [0, 91, 182, 365, 3 * 365, 5 * 365, 50 * 365],
        labels=["≤3M", "3-6M", "6-12M", "1-3Y", "3-5Y", ">5Y"],
    )
    g = spreads.assign(bucket=b).groupby(["date", "instrument", "bucket"], observed=True)
    return g["spread_bp"].agg(["median", "min", "max", "count"]).reset_index()


def relative_performance(levels: pd.DataFrame, credit_col: str, govt_col: str) -> pd.DataFrame:
    """Cumulative total-return difference (pp) between a credit and a G-Sec index."""
    df = levels[[credit_col, govt_col]].dropna()
    if df.empty:
        return pd.DataFrame()
    reb = df / df.iloc[0] * 100
    reb["excess_pp"] = reb[credit_col] - reb[govt_col]
    return reb
