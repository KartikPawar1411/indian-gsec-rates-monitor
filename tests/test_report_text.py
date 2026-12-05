"""Research-note liquidity sentence: LAF/SDF come from their own latest date, never print nan."""

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from report_outputs import liquidity_text


def _mm() -> pd.DataFrame:
    idx = pd.to_datetime(["2026-10-31", "2026-11-26", "2026-11-27"])
    return pd.DataFrame(
        {
            "net_laf_inr_cr": [np.nan, 47641.2, np.nan],
            "sdf_inr_cr": [np.nan, 142009.0, np.nan],
            "durable_liquidity_inr_cr": [702107.0, np.nan, np.nan],
        },
        index=idx,
    )


def test_uses_latest_laf_day_and_sign() -> None:
    t = liquidity_text(_mm(), date(2026, 11, 27), above=True)
    assert "nan" not in t
    assert "net injector of ₹47,641 crore through the LAF (as of 26-Nov)" in t
    assert "₹142,009 crore was parked in the SDF" in t
    assert "surplus of ₹702,107 crore (as of 31-Oct)" in t


def test_no_laf_data_omits_clause() -> None:
    mm = _mm().drop(columns=["net_laf_inr_cr", "sdf_inr_cr"])
    t = liquidity_text(mm, date(2026, 11, 27), above=False)
    assert "LAF" not in t and "nan" not in t


def test_absorption_and_deficit_wording() -> None:
    mm = _mm()
    mm.loc["2026-11-26", "net_laf_inr_cr"] = -1000.0
    mm.loc["2026-10-31", "durable_liquidity_inr_cr"] = -500.0
    t = liquidity_text(mm, date(2026, 11, 26), above=False)
    assert "net absorber of ₹1,000 crore through the LAF," in t
    assert "deficit of ₹500 crore" in t
