"""Yield-curve analytics on CCIL's Nelson-Siegel-Svensson (NSS) zero-coupon curve.

NSS spot (zero-coupon) rate at maturity m years, exactly as CCIL publishes it::

    z(m) = β0 + (β1 + β2) (1 - e^{-m/τ1}) / (m/τ1) - β2 e^{-m/τ1}
              + β3 [ (1 - e^{-m/τ2}) / (m/τ2) - e^{-m/τ2} ]

with the limit z(0) = β0 + β1. β0 is the long-run level, β1 the short-end component, β2 and
β3 humps located near τ1 and τ2.

Compounding convention
----------------------
CCIL does not state the compounding basis on its website, so it was tested rather than
assumed. ``compounding_diagnostic`` prices CCIL's own tenor-wise benchmark G-Secs on the
published curve under each convention and compares the implied YTM with CCIL's quoted YTM.
On 26-Nov-2026, for bonds beyond 5 years, the RMSE was 5.8 bp (continuous), 12.5 bp
(semi-annual) and 24.6 bp (annual), robust to where in the maturity year the bond matures.
Continuous compounding is therefore the default; every function still takes ``compounding``
explicitly. (The short end fits poorly under every convention: the curve sits 10-55 bp below
the 2028 benchmark and T-bills — see METHODOLOGY.md.)

All rates in/out are in **percent**; maturities in **years** (ACT/365).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import brentq, least_squares

from gsec_monitor.errors import InsufficientDataError

Compounding = Literal["semiannual", "annual", "continuous"]
FloatArray = NDArray[np.float64]

KEY_TENORS: tuple[float, ...] = (0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 20, 30)


@dataclass(frozen=True)
class NSSParams:
    beta0: float
    beta1: float
    beta2: float
    beta3: float
    tau1: float
    tau2: float

    @classmethod
    def from_mapping(cls, row: pd.Series | dict[str, float]) -> NSSParams:
        return cls(*(float(row[k]) for k in ("beta0", "beta1", "beta2", "beta3", "tau1", "tau2")))

    def as_tuple(self) -> tuple[float, ...]:
        return (self.beta0, self.beta1, self.beta2, self.beta3, self.tau1, self.tau2)


def nss_zero(m: ArrayLike, p: NSSParams) -> FloatArray:
    """NSS zero rate (%) at maturities ``m`` (years). Handles m → 0 analytically."""
    m_ = np.atleast_1d(np.asarray(m, dtype=np.float64))
    if np.any(m_ < 0):
        raise ValueError("maturities must be non-negative")
    out = np.empty_like(m_)
    small = m_ < 1e-10
    out[small] = p.beta0 + p.beta1
    mm = m_[~small]
    x1, x2 = mm / p.tau1, mm / p.tau2
    e1, e2 = np.exp(-x1), np.exp(-x2)
    l1 = (1 - e1) / x1
    l2 = (1 - e2) / x2
    out[~small] = p.beta0 + (p.beta1 + p.beta2) * l1 - p.beta2 * e1 + p.beta3 * (l2 - e2)
    return out.reshape(np.shape(m))  # scalar in → 0-d out, so float(...) works for callers


def discount_factor(
    m: ArrayLike, zero_pct: ArrayLike, compounding: Compounding = "continuous"
) -> FloatArray:
    """DF from a zero rate (%) under the stated compounding."""
    m_ = np.asarray(m, dtype=np.float64)
    z = np.asarray(zero_pct, dtype=np.float64) / 100.0
    if compounding == "semiannual":
        return np.asarray((1 + z / 2) ** (-2 * m_), dtype=np.float64)
    if compounding == "annual":
        return np.asarray((1 + z) ** (-m_), dtype=np.float64)
    return np.asarray(np.exp(-z * m_), dtype=np.float64)


def zero_from_df(
    m: ArrayLike, df: ArrayLike, compounding: Compounding = "continuous"
) -> FloatArray:
    m_ = np.asarray(m, dtype=np.float64)
    d = np.asarray(df, dtype=np.float64)
    if compounding == "semiannual":
        return np.asarray(200.0 * (d ** (-1 / (2 * m_)) - 1), dtype=np.float64)
    if compounding == "annual":
        return np.asarray(100.0 * (d ** (-1 / m_) - 1), dtype=np.float64)
    return np.asarray(-100.0 * np.log(d) / m_, dtype=np.float64)


def nss_discount(m: ArrayLike, p: NSSParams, compounding: Compounding = "continuous") -> FloatArray:
    m_ = np.asarray(m, dtype=np.float64)
    return discount_factor(m_, nss_zero(m_, p), compounding)


def coupon_times(maturity: float, freq: int = 2) -> FloatArray:
    """Coupon times (years) counted back from maturity in steps of 1/freq; first may be short."""
    n = int(np.ceil(maturity * freq - 1e-9))
    return np.asarray(maturity - np.arange(n)[::-1] / freq, dtype=np.float64)


def par_yield(
    maturities: ArrayLike, p: NSSParams, freq: int = 2, compounding: Compounding = "continuous"
) -> FloatArray:
    """Par coupon (%) of a bullet bond paying ``freq`` coupons a year, priced off the curve.

    Par means the *clean* price is 100. With accrued fraction a of the current coupon period,
        c/freq · Σ DF(t_i) + DF(T) − a · c/freq = 1
        ⇒ c = freq · (1 − DF(T)) / (Σ DF(t_i) − a)
    For maturities on a coupon date a = 0 and this is the textbook formula. (An earlier version
    omitted the accrued term and produced a saw-tooth par curve between coupon dates; caught
    by visual inspection of the curve chart.)
    """
    out = []
    for T in np.atleast_1d(np.asarray(maturities, dtype=np.float64)):
        t = coupon_times(float(T), freq)
        dfs = nss_discount(t, p, compounding)
        accrued = 1.0 - t[0] * freq  # fraction of the current coupon period already accrued
        out.append(100.0 * freq * (1 - dfs[-1]) / (dfs.sum() - max(accrued, 0.0)))
    return np.asarray(out, dtype=np.float64)


def forward_rate(
    t1: ArrayLike, t2: ArrayLike, p: NSSParams, compounding: Compounding = "continuous"
) -> FloatArray:
    """Forward rate (%) between t1 and t2, in the same compounding as the zero curve.

    1y1y = forward_rate(1, 2); 5y5y = forward_rate(5, 10).
    """
    a = np.asarray(t1, dtype=np.float64)
    b = np.asarray(t2, dtype=np.float64)
    if np.any(b <= a):
        raise ValueError("t2 must exceed t1")
    d1 = np.where(a > 0, nss_discount(np.maximum(a, 1e-12), p, compounding), 1.0)
    d2 = nss_discount(b, p, compounding)
    ratio = d1 / d2
    tau = b - a
    if compounding == "semiannual":
        return np.asarray(200.0 * (ratio ** (1 / (2 * tau)) - 1), dtype=np.float64)
    if compounding == "annual":
        return np.asarray(100.0 * (ratio ** (1 / tau) - 1), dtype=np.float64)
    return np.asarray(100.0 * np.log(ratio) / tau, dtype=np.float64)


def bond_price(
    coupon_pct: float,
    maturity: float,
    p: NSSParams,
    freq: int = 2,
    compounding: Compounding = "continuous",
) -> float:
    """Dirty price per 100 face of a bullet bond discounted on the NSS curve."""
    t = coupon_times(maturity, freq)
    dfs = nss_discount(t, p, compounding)
    return float(100.0 * (coupon_pct / 100 / freq * dfs.sum() + dfs[-1]))


def bond_ytm(price: float, coupon_pct: float, maturity: float, freq: int = 2) -> float:
    """Yield to maturity (%, compounded ``freq`` times a year) from a dirty price."""
    t = coupon_times(maturity, freq)

    def f(y: float) -> float:
        dfs = (1 + y / freq) ** (-freq * t)
        return float(100 * (coupon_pct / 100 / freq * dfs.sum() + dfs[-1]) - price)

    return 100.0 * brentq(f, -0.05, 1.0, xtol=1e-12)


def par_bond_risk(
    maturity: float, p: NSSParams, freq: int = 2, compounding: Compounding = "continuous"
) -> dict[str, float]:
    """Par yield, modified duration and DV01 (₹ per ₹100 face per 1 bp) of a par bond.

    DV01 is computed by bumping the bond's own yield ±1 bp (central difference); modified
    duration = DV01 / price × 10 000.
    """
    c = float(par_yield([maturity], p, freq, compounding)[0])
    t = coupon_times(maturity, freq)

    def price_at(y_pct: float) -> float:
        dfs = (1 + y_pct / 100 / freq) ** (-freq * t)
        return float(100 * (c / 100 / freq * dfs.sum() + dfs[-1]))

    pv = price_at(c)
    dv01 = (price_at(c - 0.01) - price_at(c + 0.01)) / 2
    return {
        "par_yield_pct": c,
        "price": pv,
        "dv01_per_100": dv01,
        "modified_duration": dv01 / pv * 1e4,
    }


# ----------------------------------------------------------------------------- curve frames
def curve_table(
    p: NSSParams, tenors: Sequence[float] = KEY_TENORS, compounding: Compounding = "continuous"
) -> pd.DataFrame:
    t = np.asarray(tenors, dtype=np.float64)
    return pd.DataFrame(
        {
            "tenor_years": t,
            "zero_pct": nss_zero(t, p),
            "par_pct": par_yield(t, p, compounding=compounding),
            "discount_factor": nss_discount(t, p, compounding),
        }
    )


def curve_shape_metrics(p: NSSParams, compounding: Compounding = "continuous") -> dict[str, float]:
    """Spreads (bp) and forwards (%) traders quote, all on the par curve unless stated."""
    par = dict(
        zip([2, 5, 10, 30], par_yield([2, 5, 10, 30], p, compounding=compounding), strict=True)
    )
    return {
        "par_2y_pct": par[2],
        "par_5y_pct": par[5],
        "par_10y_pct": par[10],
        "par_30y_pct": par[30],
        "slope_2s10s_bp": (par[10] - par[2]) * 100,
        "slope_5s10s_bp": (par[10] - par[5]) * 100,
        "slope_10s30s_bp": (par[30] - par[10]) * 100,
        "fly_2s5s10s_bp": (2 * par[5] - par[2] - par[10]) * 100,
        "fwd_1y1y_pct": float(forward_rate(1, 2, p, compounding)),
        "fwd_5y5y_pct": float(forward_rate(5, 10, p, compounding)),
        "zero_short_end_pct": p.beta0 + p.beta1,
        "zero_long_end_pct": p.beta0,
    }


def curve_change_bp(
    today: NSSParams,
    prev: NSSParams,
    tenors: Sequence[float] = KEY_TENORS,
    compounding: Compounding = "continuous",
) -> pd.DataFrame:
    t = np.asarray(tenors, dtype=np.float64)
    return pd.DataFrame(
        {
            "tenor_years": t,
            "zero_change_bp": (nss_zero(t, today) - nss_zero(t, prev)) * 100,
            "par_change_bp": (
                par_yield(t, today, compounding=compounding)
                - par_yield(t, prev, compounding=compounding)
            )
            * 100,
        }
    )


def curve_history(
    params: pd.DataFrame,
    tenors: Sequence[float] = KEY_TENORS,
    kind: Literal["zero", "par"] = "par",
    compounding: Compounding = "continuous",
) -> pd.DataFrame:
    """Date × tenor matrix of zero or par yields (%) from a frame of daily NSS parameters."""
    rows = {}
    for d, row in params.sort_index().iterrows():
        pr = NSSParams.from_mapping(row)
        rows[d] = (
            nss_zero(tenors, pr)
            if kind == "zero"
            else par_yield(tenors, pr, compounding=compounding)
        )
    return pd.DataFrame.from_dict(rows, orient="index", columns=list(tenors))


def curve_pca(curves: pd.DataFrame, n_components: int = 3, min_obs: int = 60) -> dict[str, object]:
    """PCA of daily curve *changes* (bp). Returns loadings, explained variance and scores.

    Uses changes, not levels, because yield levels are non-stationary. Requires ``min_obs``
    daily changes; raises InsufficientDataError otherwise (dashboards show why).
    """
    from sklearn.decomposition import PCA

    chg = curves.sort_index().diff().dropna() * 100
    if len(chg) < min_obs:
        raise InsufficientDataError(
            f"curve PCA needs {min_obs} daily changes; only {len(chg)} available"
        )
    pca = PCA(n_components=n_components)
    scores = pca.fit_transform(chg.to_numpy())
    loadings = pd.DataFrame(
        pca.components_.T, index=chg.columns, columns=[f"PC{i + 1}" for i in range(n_components)]
    )
    # sign convention: PC1 loads positively on average (a rise in yields)
    for c in loadings.columns:
        if loadings[c].sum() < 0:
            loadings[c] *= -1
            scores[:, loadings.columns.get_loc(c)] *= -1
    return {
        "loadings": loadings,
        "explained_variance_ratio": pca.explained_variance_ratio_,
        "scores": pd.DataFrame(scores, index=chg.index, columns=loadings.columns),
        "n_obs": len(chg),
    }


# ----------------------------------------------------------------------------- fitting
def fit_nss(
    maturities: ArrayLike,
    yields_pct: ArrayLike,
    weights: ArrayLike | None = None,
    x0: NSSParams | None = None,
) -> NSSParams:
    """Least-squares NSS fit to zero yields (%), τ bounded to (0.05, 30) years.

    Used to demonstrate / test the model; production curves are CCIL's published parameters.
    """
    m = np.asarray(maturities, dtype=np.float64)
    y = np.asarray(yields_pct, dtype=np.float64)
    if len(m) < 6:
        raise InsufficientDataError("NSS has 6 parameters; need at least 6 points to fit")
    w = np.ones_like(y) if weights is None else np.asarray(weights, dtype=np.float64)
    start = x0.as_tuple() if x0 else (y[-1], y[0] - y[-1], 0.0, 0.0, 2.0, 0.5)

    def resid(x: FloatArray) -> FloatArray:
        return np.asarray(w * (nss_zero(m, NSSParams(*x)) - y), dtype=np.float64)

    res = least_squares(
        resid,
        np.asarray(start, dtype=np.float64),
        bounds=([-5, -20, -30, -30, 0.05, 0.05], [25, 20, 30, 30, 30, 30]),
    )
    return NSSParams(*res.x)


def compounding_diagnostic(p: NSSParams, bonds: pd.DataFrame) -> pd.DataFrame:
    """Compare CCIL tenor-wise YTMs with yields implied by the NSS curve under each convention.

    ``bonds`` needs columns ``coupon_pct``, ``maturity_years`` and ``ytm_pct`` (market). For
    each convention the bond is priced on the curve and its YTM recomputed; the error column is
    model − market in bp. Maturity dates of G-Secs are not in CCIL's table (only the year), so
    callers pass an approximate maturity and the result is a diagnostic, not a pricing tool.
    """
    out = []
    for conv in ("semiannual", "annual", "continuous"):
        for b in bonds.itertuples(index=False):
            px = bond_price(b.coupon_pct, b.maturity_years, p, compounding=conv)
            y = bond_ytm(px, b.coupon_pct, b.maturity_years)
            out.append(
                {
                    "compounding": conv,
                    "security": getattr(b, "security", ""),
                    "maturity_years": b.maturity_years,
                    "market_ytm_pct": b.ytm_pct,
                    "model_ytm_pct": y,
                    "error_bp": (y - b.ytm_pct) * 100,
                }
            )
    return pd.DataFrame(out)
