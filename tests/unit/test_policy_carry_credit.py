"""MPC parsing, carry/roll-down, event study and credit spreads (synthetic inputs only)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from gsec_monitor.analytics import curves as C
from gsec_monitor.analytics.carry import carry_rolldown
from gsec_monitor.analytics.credit import relative_performance, spreads_to_curve
from gsec_monitor.analytics.event_study import event_car, event_study
from gsec_monitor.data import ftrac, mpc
from gsec_monitor.errors import InsufficientDataError, ParseError, SchemaChangedError

MARK = "<!-- SYNTHETIC TEST FIXTURE - NOT MARKET DATA -->"


def statement(sentence: str, d: str = "Oct 07, 2026") -> bytes:
    return (
        f"<html><body>{MARK}<p>Date : {d}</p><p>Decisions. {sentence} The MPC also decided "
        "to change the stance to calibrated tightening.</p></body></html>"
    ).encode()


# ----------------------------------------------------------------------------- MPC parsing
@pytest.mark.parametrize(
    ("sentence", "decision", "bp", "level"),
    [
        (
            "the MPC voted unanimously to increase the policy repo rate under the liquidity "
            "adjustment facility (LAF) by 25 bps to 5.50 per cent.",
            "hike",
            25,
            5.50,
        ),
        (
            "the MPC decided unanimously to keep the policy repo rate under the liquidity adjustment "
            "facility (LAF) unchanged at 5.25 per cent;",
            "hold",
            0,
            5.25,
        ),
        (
            "the MPC voted by a majority of 5 to 1, to reduce the policy repo rate by 50 basis points "
            "to 5.50 per cent.",
            "cut",
            -50,
            5.50,
        ),
    ],
)
def test_decision_variants(sentence: str, decision: str, bp: int, level: float) -> None:
    d = mpc.parse_decision(statement(sentence))
    assert (d.decision, d.change_bp, d.repo_after_pct) == (decision, bp, level)
    assert d.statement_date == date(2026, 10, 7)
    assert d.stance == "calibrated tightening"


def test_unrecognised_wording_raises() -> None:
    with pytest.raises(ParseError):
        mpc.parse_decision(statement("Rates were left as they were."))


def test_statement_links() -> None:
    page = (
        f"<html><body>{MARK}<a href='https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay"
        ".aspx?prid=1'>Governor’s Statement: October 7, 2026</a><a href='/x'>Other</a>"
        "</body></html>"
    ).encode()
    assert mpc.parse_statement_links(page) == [
        (date(2026, 10, 7), "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=1")
    ]


# ----------------------------------------------------------------------------- carry
def test_flat_curve_has_no_rolldown() -> None:
    flat = C.NSSParams(7.0, 0.0, 0.0, 0.0, 5.0, 1.0)
    t = carry_rolldown(flat, funding_pct=6.0, horizon_years=0.25, tenors=[5, 10])
    assert np.allclose(t["rolldown_bp"], 0.0, atol=1e-6)
    # carry = yield accrual over 3 months − simple funding cost, in bp of price
    acc = (1 + t["par_yield_pct"] / 200) ** 0.5 - 1
    assert t["carry_bp"].to_numpy() == pytest.approx(((acc - 0.06 * 0.25) * 1e4).to_numpy())


def test_upward_curve_has_positive_rolldown() -> None:
    up = C.NSSParams(7.5, -2.0, 0.0, 0.0, 3.0, 1.0)
    t = carry_rolldown(up, funding_pct=5.5, tenors=[2, 10])
    assert (t["rolldown_bp"] > 0).all()
    assert (t["breakeven_yield_rise_bp"] == t["total_bp"] / t["mod_duration"]).all()


# ----------------------------------------------------------------------------- event study
def _synthetic_levels() -> tuple[pd.DataFrame, date]:
    idx = pd.bdate_range("2026-01-01", periods=120)
    rng = np.random.default_rng(1)
    r = rng.normal(0.01, 0.1, len(idx))
    ev = idx[90]
    r[90] += 1.0  # +1 % abnormal return on the event day
    lv = pd.DataFrame({"idx": 100 * np.exp(np.cumsum(r) / 100)}, index=idx)
    return lv, ev.date()


def test_event_car_recovers_injected_jump() -> None:
    lv, ev = _synthetic_levels()
    rets = np.log(lv["idx"] / lv["idx"].shift(1)) * 100
    res = event_car(rets, ev, window=(0, 0))
    assert res["car_pct"] == pytest.approx(1.0, abs=0.15)
    assert res["t_stat"] > 5


def test_event_outside_data_is_reported() -> None:
    lv, _ = _synthetic_levels()
    rets = np.log(lv["idx"] / lv["idx"].shift(1)) * 100
    with pytest.raises(InsufficientDataError):
        event_car(rets, lv.index[5].date())


def test_event_study_withholds_t_for_few_events() -> None:
    lv, ev = _synthetic_levels()
    events = pd.DataFrame({"statement_date": [ev], "decision": ["hike"], "change_bp": [25]})
    _, avg = event_study(lv, events)
    assert avg["n_events"].iloc[0] == 1 and np.isnan(avg["t_stat"].iloc[0])


# ----------------------------------------------------------------------------- credit
def test_quote_on_curve_has_zero_spread() -> None:
    p = C.NSSParams(7.0, -1.0, 0.5, 0.2, 4.0, 1.0)
    d = date(2026, 3, 2)
    days = 182
    z = float(C.nss_zero([days / 365], p)[0])
    mm = (np.exp(z / 100 * days / 365) - 1) * 365 / days * 100
    quotes = pd.DataFrame(
        {
            "date": [d, d],
            "instrument": ["CD", "NCD"],
            "residual_days": [days, 5 * 365],
            "ytm_pct": [mm, float(C.par_yield([5.0], p)[0]) + 1.0],
        }
    )
    params = pd.DataFrame([p.__dict__], index=[pd.Timestamp(d)])
    out = spreads_to_curve(quotes, params)
    assert out["spread_bp"].iloc[0] == pytest.approx(0.0, abs=1e-6)
    assert out["spread_bp"].iloc[1] == pytest.approx(100.0, abs=1e-6)


def test_relative_performance() -> None:
    lv = pd.DataFrame(
        {"a": [100, 110], "b": [100, 105]}, index=pd.bdate_range("2026-01-01", periods=2)
    )
    assert relative_performance(lv, "a", "b")["excess_pp"].iloc[-1] == pytest.approx(5.0)


def test_ftrac_grid_parsing() -> None:
    hdr = "".join(f"<th>{h}</th>" for h in ftrac.CD_HEADER)
    row = (
        "<td>INE000X01234</td><td>SYNTHETIC BANK CD</td><td>26-Feb-2027</td><td>91</td>"
        "<td>T+0</td><td>3</td><td>150.00</td><td>98.5</td><td>6.10</td><td>98.4</td>"
        "<td>98.6</td><td>98.4</td><td>98.5</td><td>6.12</td>"
    )
    dash = "<td>-</td>" * len(ftrac.CD_HEADER)
    page = (
        f"<html><body>{MARK}27-Nov-2026<table id='ctl00_grvCDSecondaryMarketWatch'>"
        f"<tr>{hdr}</tr><tr>{row}</tr><tr>{dash}</tr></table></body></html>"
    ).encode()
    df = ftrac.parse_cd_market_watch(page)
    assert len(df) == 1 and df["ytm_pct"].iloc[0] == 6.12
    assert df["date"].iloc[0] == date(2026, 11, 27)


def test_ftrac_missing_grid_is_schema_change() -> None:
    with pytest.raises(SchemaChangedError):
        ftrac.parse_cd_market_watch(b"<html><body><table id='x'></table></body></html>")


def test_corp_yields_requires_documented_columns() -> None:
    with pytest.raises(SchemaChangedError):
        ftrac.normalize_corp_yields(pd.DataFrame({"isin": ["x"]}))
