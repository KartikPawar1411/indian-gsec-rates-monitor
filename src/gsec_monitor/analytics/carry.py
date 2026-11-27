"""Carry and roll-down of par G-Secs on the CCIL curve (exact repricing, unchanged curve).

A par bond of maturity T (semi-annual coupon c = par yield y_T, so it prices at 100 today) is
repriced after a horizon h on the **same** zero curve, i.e. every cash flow is discounted at
the zero rate for its *new*, shorter time to payment:

    total return        R   = P_h / 100 − 1,     P_h = Σ CF_i · DF(t_i − h)   (no coupon inside h)
    yield accrual       A   = (1 + y_T/2)^{2h} − 1   (return if the bond's own yield is unchanged)
    roll-down                = R − A               (extra return from ageing down a sloped curve)
    carry                    = A − r_f · h          (yield accrual minus overnight funding, simple)
    breakeven yield rise     = (carry + roll-down) / ModDur(T − h)

On a flat curve roll-down is exactly zero. This is the standard "where on the curve do I get
paid to own duration" ranking; it assumes the curve does not move and funding stays at today's
overnight rate, and ignores transaction costs and repo specialness. It is not a forecast.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from gsec_monitor.analytics import curves as C

DEFAULT_TENORS: tuple[float, ...] = (1, 2, 3, 5, 7, 10, 14, 20, 30)


def carry_rolldown(
    p: C.NSSParams,
    funding_pct: float,
    horizon_years: float = 0.25,
    tenors: Sequence[float] = DEFAULT_TENORS,
    compounding: C.Compounding = "continuous",
) -> pd.DataFrame:
    """Carry, roll-down and breakeven by tenor (all in bp of price unless stated)."""
    rows = []
    for T in tenors:
        if horizon_years >= T:
            continue
        y_T = float(C.par_yield([T], p, compounding=compounding)[0])
        t = C.coupon_times(T)
        cf = np.full(len(t), y_T / 2)
        cf[-1] += 100.0
        if t[0] <= horizon_years:
            raise ValueError("horizon must end before the first coupon")
        p_h = float(np.sum(cf * C.nss_discount(t - horizon_years, p, compounding)))
        total = p_h / 100 - 1
        accrual = (1 + y_T / 200) ** (2 * horizon_years) - 1
        dur = C.par_bond_risk(T - horizon_years, p, compounding=compounding)["modified_duration"]
        carry_bp = (accrual - funding_pct / 100 * horizon_years) * 1e4
        roll_bp = (total - accrual) * 1e4
        rows.append(
            {
                "tenor_years": T,
                "par_yield_pct": y_T,
                "funding_pct": funding_pct,
                "mod_duration": dur,
                "carry_bp": carry_bp,
                "rolldown_bp": roll_bp,
                "total_bp": carry_bp + roll_bp,
                "breakeven_yield_rise_bp": (carry_bp + roll_bp) / dur if dur > 0 else np.nan,
            }
        )
    return pd.DataFrame(rows)
