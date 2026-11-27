"""End-to-end: synthetic fixture files -> loaders -> store -> rates pipeline.

Runs inside pytest's tmp_path. Everything loaded is tagged SYNTHETIC_TEST_FIXTURE and the
dashboard guard must refuse the resulting store.
"""

from __future__ import annotations

import io
from datetime import date

import pandas as pd
import pytest
from conftest import put_fixture
from fixtures import make_fixtures as fx

from gsec_monitor import pipeline
from gsec_monitor.data import loaders, manual
from gsec_monitor.errors import SyntheticDataError
from gsec_monitor.storage import SYNTHETIC_SOURCE, assert_real_market_store

pytestmark = pytest.mark.integration
DATES = [date(2026, 3, 2), date(2026, 3, 3)]


@pytest.fixture
def loaded(settings, store, raw):
    for d in DATES:
        m = put_fixture(raw, store, fx.index_close(d), "nse_index_close", d, "ic.csv", "csv")
        loaders.load_nse_index_close(store, settings, m, raw.read(m.relative_path))
        m = put_fixture(raw, store, fx.rbi_mmo(d), "rbi_mmo", d, "mmo.html", "html")
        loaders.load_rbi_mmo(store, settings, m, raw.read(m.relative_path))
    for ds, page in [
        ("ccil_zcyc", fx.ccil_zcyc(DATES[1], DATES[0])),
        ("ccil_tenor_yields", fx.ccil_tenor(DATES[1])),
        ("ccil_money_market", fx.ccil_money_market(DATES[1])),
    ]:
        m = put_fixture(raw, store, page, ds, DATES[1], f"{ds}.html", "html")
        loaders.load_ccil_page(store, settings, m, raw.read(m.relative_path))
    m = put_fixture(raw, store, fx.rbi_home(), "rbi_policy_rates", DATES[1], "home.html", "html")
    loaders.load_rbi_policy(store, settings, m, raw.read(m.relative_path))
    return store


def test_every_row_is_tagged_synthetic(loaded) -> None:
    assert loaded.sources_present() == {SYNTHETIC_SOURCE}


def test_dashboard_guard_refuses_synthetic_store(loaded) -> None:
    with pytest.raises(SyntheticDataError):
        assert_real_market_store(loaded)


def test_reloading_same_file_is_noop(loaded, settings, raw) -> None:
    m = put_fixture(
        raw, loaded, fx.index_close(DATES[0]), "nse_index_close", DATES[0], "ic.csv", "csv"
    )
    res = loaders.load_nse_index_close(loaded, settings, m, raw.read(m.relative_path))
    assert res["inserted"] == 0 and res["revised"] == 0 and res["unchanged"] > 0


def test_index_close_duplicate_reported(loaded) -> None:
    v = loaded.validation_summary(["nse_index_close"])
    assert "duplicates_exact" in set(v["check_name"])


def test_rates_pipeline_builds_curve(loaded, settings) -> None:
    out = pipeline.build(loaded, settings)
    assert len(out["nss_params"]) == 2
    assert {"zero_pct", "par_pct", "fwd3m_pct"} <= set(out["curve_grid"].columns)
    chg = out["curve_change"]
    assert chg["zero_change_bp"].iloc[-1] == pytest.approx(1.0, abs=1e-6)  # beta0 +1 bp
    assert set(out["market_vs_model"]["instrument_class"]) == {"TBILL", "GSEC", "SDL"}
    assert {"repo_in_force", "sdf", "msf"} <= set(out["money_market"].columns)


def test_risk_free_curve_export(loaded, settings) -> None:
    out = pipeline.build(loaded, settings)
    exp = out["risk_free_curve"]
    assert {"date", "tenor_years", "zero_pct", "compounding", "source"} <= set(exp.columns)
    assert (exp["compounding"] == "continuous").all()
    path = settings.processed_dir / "exports" / "risk_free_curve.parquet"
    assert path.is_file()
    assert (pd.read_parquet(path)["source"] == SYNTHETIC_SOURCE).all()


def test_manual_excel_import_idempotent(settings, store, raw, tmp_path) -> None:
    table = pd.DataFrame(
        {
            "Date": ["03-03-2026", "02-03-2026"],
            "ß0": [7.0, 7.0],
            "ß1": [-1.5, -1.5],
            "ß2": [2.0, 2.0],
            "ß3": [1.0, 1.0],
            "tau1": [5.0, 5.0],
            "tau2": [1.5, 1.5],
        }
    )
    buf = io.BytesIO()
    table.to_excel(buf, index=False)
    f = tmp_path / "ccil_zcyc__export.xlsx"
    f.write_bytes(buf.getvalue())
    r1 = manual.import_file(f, settings, store, raw, SYNTHETIC_SOURCE, "ccil_zcyc")
    r2 = manual.import_file(f, settings, store, raw, SYNTHETIC_SOURCE, "ccil_zcyc")
    assert r1["new_raw_file"] and not r2["new_raw_file"]
    assert r1["inserted"] == 12 and r2["inserted"] == 0
