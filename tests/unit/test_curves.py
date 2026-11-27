from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from gsec_monitor.analytics import curves as C
from gsec_monitor.errors import InsufficientDataError

P = C.NSSParams(7.3485, -1.9009, 4.5822, 2.9311, 20.0, 2.0796)  # shape of a real CCIL curve


def test_short_end_limit() -> None:
    assert C.nss_zero([0.0], P)[0] == pytest.approx(P.beta0 + P.beta1)
    assert C.nss_zero([1e-6], P)[0] == pytest.approx(P.beta0 + P.beta1, abs=1e-5)


def test_long_end_tends_to_beta0() -> None:
    assert C.nss_zero([1e6], P)[0] == pytest.approx(P.beta0, abs=1e-3)


@pytest.mark.parametrize("comp", ["continuous", "semiannual", "annual"])
def test_df_zero_round_trip(comp: C.Compounding) -> None:
    m = np.array([0.5, 2, 10, 30])
    z = C.nss_zero(m, P)
    np.testing.assert_allclose(
        C.zero_from_df(m, C.discount_factor(m, z, comp), comp), z, atol=1e-10
    )


@pytest.mark.parametrize("comp", ["continuous", "semiannual"])
def test_par_bond_prices_at_par(comp: C.Compounding) -> None:
    for T in (1.0, 5.0, 10.0, 30.0):
        c = C.par_yield([T], P, compounding=comp)[0]
        assert C.bond_price(c, T, P, compounding=comp) == pytest.approx(100.0, abs=1e-9)


def test_ytm_inverts_price() -> None:
    px = C.bond_price(7.0, 9.5, P)
    y = C.bond_ytm(px, 7.0, 9.5)
    t = C.coupon_times(9.5)
    dfs = (1 + y / 200) ** (-2 * t)
    assert 100 * (0.035 * dfs.sum() + dfs[-1]) == pytest.approx(px, abs=1e-8)


def test_forward_consistency() -> None:
    # (1+z2)^t2 = (1+z1)^t1 (1+f)^(t2-t1) in continuous terms: z2 t2 = z1 t1 + f (t2 - t1)
    f = float(C.forward_rate(5, 10, P, "continuous"))
    z5, z10 = C.nss_zero([5, 10], P)
    assert z10 * 10 == pytest.approx(z5 * 5 + f * 5, abs=1e-9)


def test_shape_metrics_units() -> None:
    m = C.curve_shape_metrics(P)
    assert m["slope_2s10s_bp"] == pytest.approx((m["par_10y_pct"] - m["par_2y_pct"]) * 100)


def test_dv01_positive_and_increasing_with_maturity() -> None:
    d = [C.par_bond_risk(t, P)["dv01_per_100"] for t in (2, 5, 10, 30)]
    assert all(x > 0 for x in d)
    assert d == sorted(d)


def test_fit_nss_recovers_curve() -> None:
    m = np.array([0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 20, 30])
    y = C.nss_zero(m, P)
    fit = C.fit_nss(m, y, x0=C.NSSParams(7, -2, 4, 3, 15, 2))
    np.testing.assert_allclose(C.nss_zero(m, fit), y, atol=2e-3)


def test_fit_nss_needs_six_points() -> None:
    with pytest.raises(InsufficientDataError):
        C.fit_nss([1, 2, 3], [5, 6, 7])


def test_pca_requires_history() -> None:
    curves = pd.DataFrame(np.random.default_rng(0).normal(size=(10, 4)), columns=[1, 2, 5, 10])
    with pytest.raises(InsufficientDataError):
        C.curve_pca(curves)


def test_pca_finds_level_factor() -> None:
    rng = np.random.default_rng(1)
    level = rng.normal(0, 0.05, 300).cumsum()
    tenors = [1, 2, 5, 10, 30]
    curves = pd.DataFrame({t: 6 + level + rng.normal(0, 0.002, 300) for t in tenors})
    out = C.curve_pca(curves)
    assert out["explained_variance_ratio"][0] > 0.9
    assert (out["loadings"]["PC1"] > 0).all()


def test_par_curve_smooth_between_coupon_dates() -> None:
    # regression: omitting accrued interest produced a saw-tooth par curve off coupon dates
    grid = np.arange(0.25, 30.01, 0.25)
    par = C.par_yield(grid, P)
    assert np.abs(np.diff(par, 2)).max() < 0.05  # second difference: no zig-zag
    clean = C.bond_price(par[2], grid[2], P) - par[2] / 2 * (1 - C.coupon_times(grid[2])[0] * 2)
    assert clean == pytest.approx(100.0, abs=1e-9)  # 0.75y par bond: clean price = 100
