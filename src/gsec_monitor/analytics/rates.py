"""Money-market and spread analytics for the INR rates monitor."""

from __future__ import annotations

import numpy as np
import pandas as pd


def corridor_position(rate_pct: float, sdf_pct: float, msf_pct: float) -> float:
    """Where an overnight rate sits in the LAF corridor: 0 = SDF floor, 1 = MSF ceiling.

    Values outside [0, 1] mean the rate traded outside the corridor (possible for individual
    trades; the weighted average normally stays inside).
    """
    width = msf_pct - sdf_pct
    if not np.isfinite(width) or width <= 0:
        return float("nan")
    return (rate_pct - sdf_pct) / width


def spreads_to_policy(overnight: dict[str, float], repo_pct: float) -> pd.DataFrame:
    """Spread (bp) of each overnight segment's weighted-average rate to the policy repo rate.

    A negative spread (rates below repo) is the classic signature of surplus system liquidity:
    banks with excess reserves lend in TREPS / market repo below the policy rate, with the SDF
    as the effective floor.
    """
    rows = [
        {"segment": k, "rate_pct": v, "spread_to_repo_bp": (v - repo_pct) * 100}
        for k, v in overnight.items()
        if np.isfinite(v)
    ]
    return pd.DataFrame(rows)


def money_market_yield_to_continuous(
    y_pct: float | np.ndarray, days: float | np.ndarray
) -> np.ndarray:
    """Convert a simple ACT/365 money-market yield into a continuously compounded zero rate.

    P = 1 / (1 + y·d/365)  ⇒  z = −ln(P) / (d/365) = ln(1 + y·d/365) · 365/d.

    Assumption: CCIL's T-Bill 'YTM' is on the simple ACT/365 money-market basis used for
    Indian T-Bills. If it were already a bond-equivalent yield the conversion would differ by
    a few bp at 3-12 months; the assumption is stated wherever the converted value is shown.
    """
    y = np.asarray(y_pct, dtype=float) / 100
    d = np.asarray(days, dtype=float)
    return np.asarray(np.log1p(y * d / 365) * 365 / d * 100)


def liquidity_regime(net_liquidity_inr_cr: float) -> str:
    """Descriptive label for the RBI net LAF position (+ injection = deficit system)."""
    if not np.isfinite(net_liquidity_inr_cr):
        return "unknown"
    if net_liquidity_inr_cr < 0:
        return "surplus (RBI absorbing)"
    return "deficit (RBI injecting)"
