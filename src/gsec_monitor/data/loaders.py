"""Turn parsed source tables into canonical observations / panel partitions.

Each ``load_*`` function takes the raw bytes plus their :class:`RawFileMeta`, parses,
validates, and writes to the :class:`MarketStore`. They are shared by the downloader, the
manual importer and ``reprocess`` (re-parsing stored raw files), so every path produces the
same rows from the same bytes.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from gsec_monitor.calendars import IST, now_ist
from gsec_monitor.config import Settings
from gsec_monitor.data import ccil, nse, rbi
from gsec_monitor.errors import ValidationFailedError
from gsec_monitor.logging import get_logger
from gsec_monitor.storage import (
    OBSERVATION_COLUMNS,
    SYNTHETIC_SOURCE,
    MarketStore,
    RawFileMeta,
    SeriesDef,
    Status,
    Unit,
)
from gsec_monitor.validation import (
    Issue,
    ValidationReport,
    validate_derivatives_panel,
    validate_index_close,
    validate_yields,
)

log = get_logger(__name__)

METHODOLOGY_VERSION = "1"


def source_label(meta: RawFileMeta, default: str) -> str:
    """Source label stamped on rows. Synthetic fixtures keep their marker end to end, so they
    can never be mistaken for (or mixed silently with) real market data."""
    return SYNTHETIC_SOURCE if meta.source == SYNTHETIC_SOURCE else default


def _slug(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", text.upper()).strip("_")


def _obs_frame(records: list[dict[str, Any]], meta: RawFileMeta, source: str,
               published_at: datetime | None) -> pd.DataFrame:
    if not records:
        return pd.DataFrame(columns=list(OBSERVATION_COLUMNS))
    df = pd.DataFrame(records)
    df["source"] = source
    df["source_file"] = meta.file_id
    df["published_at"] = published_at
    df["retrieved_at"] = meta.retrieved_at
    if "status" not in df.columns:
        df["status"] = Status.CONFIRMED.value
    df["status"] = df["status"].fillna(Status.CONFIRMED.value)
    df["methodology_version"] = METHODOLOGY_VERSION
    if "attributes" not in df.columns:
        df["attributes"] = [{} for _ in range(len(df))]
    if "currency" not in df.columns:
        df["currency"] = None
    df = df[np.isfinite(pd.to_numeric(df["value"], errors="coerce"))]
    return df[list(OBSERVATION_COLUMNS)]


def _finish(store: MarketStore, dataset: str, meta: RawFileMeta, report: ValidationReport,
            frame: pd.DataFrame | None, series: list[SeriesDef]) -> dict[str, Any]:
    store.record_validation(dataset, [i.as_dict() for i in report.issues], meta.file_id)
    if report.blocking:
        store.set_parse_status(meta.file_id, "rejected", report.summary())
        raise ValidationFailedError(report.summary())
    result: dict[str, Any] = {"dataset": dataset, "file": meta.relative_path}
    if series:
        store.register_series(series)
    if frame is not None:
        res = store.upsert_observations(frame)
        result.update(inserted=res.inserted, revised=res.revised, unchanged=res.unchanged)
    store.set_parse_status(meta.file_id, "parsed", report.summary())
    return result


# =============================================================================== NSE
def load_nse_index_close(store: MarketStore, settings: Settings, meta: RawFileMeta,
                         data: bytes) -> dict[str, Any]:
    df = nse.parse_index_close(data, meta.original_name)
    trade_date = meta.for_date or df["index_date"].iloc[0]
    report = validate_index_close(df, trade_date)
    df = df.drop_duplicates(["index_name"], keep="first")
    records: list[dict[str, Any]] = []
    series: list[SeriesDef] = []
    for row in df.itertuples(index=False):
        unit = Unit.PCT if row.slug == "INDIA_VIX" else Unit.INDEX_POINTS
        for field in ("open", "high", "low", "close"):
            sid = f"NSE.IDX.{row.slug}.{field.upper()}"
            records.append({"series_id": sid, "observation_date": row.index_date,
                            "value": getattr(row, field), "unit": unit.value,
                            "currency": None if unit == Unit.PCT else "INR",
                            "attributes": {"index_name": row.index_name}})
            series.append(SeriesDef(
                series_id=sid, description=f"{row.index_name} — {field} (NSE ind_close_all)",
                unit=unit, currency=None if unit == Unit.PCT else "INR", source="NSE",
                dataset="nse_index_close",
                category="volatility_index" if row.slug == "INDIA_VIX" else (
                    "gsec_index" if "G_SEC" in row.slug or "BOND" in row.slug
                    else "equity_index")))
    frame = _obs_frame(records, meta, source_label(meta, "NSE"), nse.parse_last_modified(meta.last_modified))
    return _finish(store, meta.dataset, meta, report, frame, series)


# =============================================================================== CCIL
def _ccil_frame_zcyc(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[SeriesDef]]:
    recs, series = [], []
    for col, unit in [("beta0", Unit.PCT), ("beta1", Unit.PCT), ("beta2", Unit.PCT),
                      ("beta3", Unit.PCT), ("tau1", Unit.YEARS), ("tau2", Unit.YEARS)]:
        sid = f"CCIL.ZCYC.{col.upper()}"
        series.append(SeriesDef(series_id=sid,
                                description=f"CCIL NSS zero-coupon curve parameter {col}",
                                unit=unit, source="CCIL", dataset="ccil_zcyc",
                                category="curve_parameter"))
        for r in df.itertuples(index=False):
            recs.append({"series_id": sid, "observation_date": r.date, "value": getattr(r, col),
                         "unit": unit.value})
    return recs, series


def _ccil_frame_tenor(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[SeriesDef]]:
    recs, series = [], []
    for r in df.itertuples(index=False):
        sid = f"CCIL.YTM.{r.instrument_class}.{_slug(r.tenor_bucket)}"
        mat = r.maturity_date.isoformat() if isinstance(r.maturity_date, date) else None
        recs.append({"series_id": sid, "observation_date": r.date, "value": r.ytm_pct,
                     "unit": Unit.PCT.value, "currency": "INR",
                     "attributes": {"security": r.security, "tenor_bucket": r.tenor_bucket,
                                    "coupon_pct": r.coupon_pct, "maturity_date": mat,
                                    "maturity_year": r.maturity_year, "issuer": r.issuer}})
        series.append(SeriesDef(
            series_id=sid, description=f"CCIL tenor-wise indicative YTM — {r.instrument_class} "
                                       f"{r.tenor_bucket} (security changes as benchmarks roll)",
            unit=Unit.PCT, currency="INR", source="CCIL", dataset="ccil_tenor_yields",
            category=f"yield_{r.instrument_class.lower()}"))
    return recs, series


def _ccil_frame_mm(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[SeriesDef]]:
    recs, series = [], []
    fields = [("wavg_pct", "WAVG", Unit.PCT), ("open_pct", "OPEN", Unit.PCT),
              ("high_pct", "HIGH", Unit.PCT), ("low_pct", "LOW", Unit.PCT),
              ("last_pct", "LAST", Unit.PCT), ("volume_inr_cr", "VOLUME", Unit.INR_CR)]
    for seg in df["segment"].unique():
        for col, fname, unit in fields:
            sid = f"CCIL.MM.{_slug(seg)}.{fname}"
            series.append(SeriesDef(series_id=sid,
                                    description=f"CCIL money market {seg} — {fname}",
                                    unit=unit, currency="INR", source="CCIL",
                                    dataset="ccil_money_market", category="money_market"))
    for r in df.itertuples(index=False):
        for col, fname, unit in fields:
            recs.append({"series_id": f"CCIL.MM.{_slug(r.segment)}.{fname}",
                         "observation_date": r.date, "value": getattr(r, col),
                         "unit": unit.value, "currency": "INR"})
    return recs, series


def _ccil_frame_spot(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[SeriesDef]]:
    recs, series = [], []
    fields = [("rate", "RATE", Unit.INR_PER_USD), ("high", "HIGH", Unit.INR_PER_USD),
              ("low", "LOW", Unit.INR_PER_USD), ("volatility", "VOLATILITY", Unit.UNSPECIFIED)]
    for col, fname, unit in fields:
        series.append(SeriesDef(series_id=f"CCIL.FX.USDINR.{fname}",
                                description=f"CCIL interbank USD/INR spot — {fname}"
                                + (" (unit not stated by CCIL)" if unit == Unit.UNSPECIFIED
                                   else ""),
                                unit=unit, currency="INR", source="CCIL",
                                dataset="ccil_spot_usdinr", category="fx_spot"))
        for r in df.itertuples(index=False):
            recs.append({"series_id": f"CCIL.FX.USDINR.{fname}", "observation_date": r.date,
                         "value": getattr(r, col), "unit": unit.value, "currency": "INR"})
    return recs, series


CCIL_PAGE_PARSERS: dict[str, Callable[[bytes], pd.DataFrame]] = {
    "ccil_zcyc": ccil.parse_zcyc_page,
    "ccil_tenor_yields": ccil.parse_tenor_yields_page,
    "ccil_money_market": ccil.parse_money_market_page,
    "ccil_spot_usdinr": ccil.parse_spot_page,
}
CCIL_TABLE_NORMALIZERS: dict[str, Callable[[pd.DataFrame], pd.DataFrame]] = {
    "ccil_zcyc": ccil.normalize_zcyc,
    "ccil_tenor_yields": ccil.normalize_tenor_yields,
    "ccil_money_market": ccil.normalize_money_market,
    "ccil_spot_usdinr": ccil.normalize_spot,
}
_CCIL_BUILDERS = {
    "ccil_zcyc": _ccil_frame_zcyc,
    "ccil_tenor_yields": _ccil_frame_tenor,
    "ccil_money_market": _ccil_frame_mm,
    "ccil_spot_usdinr": _ccil_frame_spot,
}


def load_ccil_table(store: MarketStore, settings: Settings, meta: RawFileMeta,
                    df: pd.DataFrame) -> dict[str, Any]:
    v = settings.validation
    if meta.dataset == "ccil_tenor_yields":
        report = validate_yields(df, "ytm_pct", v.yield_min_pct, v.yield_max_pct, meta.dataset)
    elif meta.dataset == "ccil_money_market":
        report = validate_yields(df, "wavg_pct", v.yield_min_pct, v.yield_max_pct, meta.dataset)
    elif meta.dataset == "ccil_spot_usdinr":
        report = ValidationReport(meta.dataset)
        from gsec_monitor.validation import check_range
        report.extend(check_range(df, "rate", v.usdinr_min, v.usdinr_max, "error"))
    else:
        report = ValidationReport(meta.dataset)
        from gsec_monitor.validation import check_nulls
        report.extend(check_nulls(df, ["beta0", "beta1", "beta2", "beta3", "tau1", "tau2"],
                                  "error"))
    recs, series = _CCIL_BUILDERS[meta.dataset](df)
    frame = _obs_frame(recs, meta, source_label(meta, "CCIL"), None)
    return _finish(store, meta.dataset, meta, report, frame, series)


def load_ccil_page(store: MarketStore, settings: Settings, meta: RawFileMeta,
                   data: bytes) -> dict[str, Any]:
    return load_ccil_table(store, settings, meta, CCIL_PAGE_PARSERS[meta.dataset](data))


# =============================================================================== RBI
def load_rbi_mmo(store: MarketStore, settings: Settings, meta: RawFileMeta, data: bytes,
                 published_at: datetime | None = None) -> dict[str, Any]:
    parsed = rbi.parse_mmo(data)
    as_on: date = parsed["as_on"]  # type: ignore[assignment]
    report = ValidationReport(meta.dataset)
    recs: list[dict[str, Any]] = []
    series: list[SeriesDef] = []

    def add(sid: str, value: float, unit: Unit, desc: str, obs_date: date = as_on,
            category: str = "money_market") -> None:
        recs.append({"series_id": sid, "observation_date": obs_date, "value": value,
                     "unit": unit.value, "currency": "INR"})
        series.append(SeriesDef(series_id=sid, description=desc, unit=unit, currency="INR",
                                source="RBI", dataset="rbi_mmo", category=category))

    segs: dict[str, dict[str, float]] = parsed["segments"]  # type: ignore[assignment]
    for slug, vals in segs.items():
        add(f"RBI.MMO.{slug}.WAVG", vals["wavg_pct"], Unit.PCT,
            f"RBI MMO {slug} weighted average rate")
        add(f"RBI.MMO.{slug}.VOLUME", vals["volume_inr_cr"], Unit.INR_CR,
            f"RBI MMO {slug} volume (one leg)")
        add(f"RBI.MMO.{slug}.LOW", vals["low_pct"], Unit.PCT, f"RBI MMO {slug} range low")
        add(f"RBI.MMO.{slug}.HIGH", vals["high_pct"], Unit.PCT, f"RBI MMO {slug} range high")
    for key, sid, unit, desc, cat in [
        ("msf_rate_pct", "RBI.MMO.MSF.RATE", Unit.PCT, "MSF rate (MMO release)", "policy_rate"),
        ("sdf_rate_pct", "RBI.MMO.SDF.RATE", Unit.PCT, "SDF rate (MMO release)", "policy_rate"),
        ("msf_amount_inr_cr", "RBI.MMO.MSF.AMOUNT", Unit.INR_CR, "MSF amount availed",
         "liquidity"),
        ("sdf_amount_inr_cr", "RBI.MMO.SDF.AMOUNT", Unit.INR_CR, "SDF amount parked",
         "liquidity"),
        ("net_liquidity_today_inr_cr", "RBI.MMO.NET_LIQ_TODAY", Unit.INR_CR,
         "Net liquidity injected from today's operations (+ injection / - absorption)",
         "liquidity"),
        ("net_liquidity_total_inr_cr", "RBI.MMO.NET_LIQ_TOTAL", Unit.INR_CR,
         "Net liquidity injected incl. outstanding operations (+ injection / - absorption)",
         "liquidity"),
    ]:
        if key in parsed:
            add(sid, float(parsed[key]), unit, desc, category=cat)  # type: ignore[arg-type]
    if "net_durable_liquidity" in parsed:
        val, as_of = parsed["net_durable_liquidity"]  # type: ignore[misc]
        if as_of is not None:
            add("RBI.MMO.NET_DURABLE_LIQUIDITY", val, Unit.INR_CR,
                "Net durable liquidity (surplus + / deficit -), own as-of date", as_of,
                "liquidity")
    frame = _obs_frame(recs, meta, source_label(meta, "RBI"), published_at)
    return _finish(store, meta.dataset, meta, report, frame, series)


def load_rbi_policy(store: MarketStore, settings: Settings, meta: RawFileMeta,
                    data: bytes) -> dict[str, Any]:
    rates = rbi.parse_homepage_policy_rates(data)
    obs_date = meta.retrieved_at.astimezone(IST).date()
    report = ValidationReport(meta.dataset)
    if {"REPO", "SDF", "MSF"} <= rates.keys():
        if not (rates["SDF"] <= rates["REPO"] <= rates["MSF"]):
            report.extend([Issue("corridor_inconsistent", "error", 1,
                                 f"SDF {rates['SDF']} <= repo {rates['REPO']} <= MSF "
                                 f"{rates['MSF']} violated")])
    recs, series = [], []
    for slug, val in rates.items():
        sid = f"RBI.POLICY.{slug}"
        recs.append({"series_id": sid, "observation_date": obs_date, "value": val,
                     "unit": Unit.PCT.value, "currency": "INR",
                     "attributes": {"basis": "rate in force on retrieval date, RBI homepage "
                                             "'Current Rates' panel"}})
        series.append(SeriesDef(series_id=sid, description=f"RBI policy rate — {slug}",
                                unit=Unit.PCT, currency="INR", source="RBI",
                                dataset="rbi_policy_rates", category="policy_rate"))
    frame = _obs_frame(recs, meta, source_label(meta, "RBI"), None)
    return _finish(store, meta.dataset, meta, report, frame, series)


# =============================================================================== MPC / credit
def load_rbi_mpc(
    store: MarketStore, settings: Settings, meta: RawFileMeta, data: bytes
) -> dict[str, Any]:
    """Governor's Statement → policy decision observations dated at the statement date."""
    from gsec_monitor.data import mpc

    dec = mpc.parse_decision(data)
    report = ValidationReport(meta.dataset)
    if not settings.validation.yield_min_pct <= dec.repo_after_pct <= 15:
        report.extend([Issue("out_of_range", "error", 1, f"repo {dec.repo_after_pct}%")])
    attrs = {"decision": dec.decision, "stance": dec.stance, "url": meta.url}
    recs = [
        {"series_id": "RBI.MPC.REPO_AFTER", "observation_date": dec.statement_date,
         "value": dec.repo_after_pct, "unit": Unit.PCT.value, "currency": "INR",
         "attributes": attrs},
        {"series_id": "RBI.MPC.CHANGE_BP", "observation_date": dec.statement_date,
         "value": float(dec.change_bp), "unit": Unit.BP.value, "currency": "INR",
         "attributes": attrs},
    ]
    series = [
        SeriesDef(series_id="RBI.MPC.REPO_AFTER", description="Policy repo rate after the MPC "
                  "decision (Governor's Statement)", unit=Unit.PCT, currency="INR",
                  frequency="event", source="RBI", dataset="rbi_mpc", category="policy_event"),
        SeriesDef(series_id="RBI.MPC.CHANGE_BP", description="Change in policy repo rate at the "
                  "MPC decision", unit=Unit.BP, currency="INR", frequency="event",
                  source="RBI", dataset="rbi_mpc", category="policy_event"),
    ]
    frame = _obs_frame(recs, meta, source_label(meta, "RBI"), None)
    return _finish(store, meta.dataset, meta, report, frame, series)


def _load_credit_panel(store: MarketStore, meta: RawFileMeta, df: pd.DataFrame,
                       panel: str, default_source: str) -> dict[str, Any]:
    report = ValidationReport(meta.dataset)
    if not df.empty:
        from gsec_monitor.validation import check_range

        report.extend(check_range(df, "ytm_pct", 0.0, 30.0, label=f"{panel}.ytm_pct (%)"))
    store.record_validation(meta.dataset, [i.as_dict() for i in report.issues], meta.file_id)
    if report.blocking:
        store.set_parse_status(meta.file_id, "rejected", report.summary())
        raise ValidationFailedError(report.summary())
    written = 0
    for d, g in df.groupby("date") if not df.empty else []:
        g = g.assign(source=source_label(meta, default_source), source_file=meta.file_id,
                     retrieved_at=meta.retrieved_at)
        written += int(store.write_panel(panel, d, g, meta.file_id))
    store.set_parse_status(meta.file_id, "parsed", f"{len(df)} quotes")
    return {"dataset": meta.dataset, "rows": len(df), "partitions_written": written}


def load_ftrac_cd(
    store: MarketStore, settings: Settings, meta: RawFileMeta, data: bytes
) -> dict[str, Any]:
    from gsec_monitor.data import ftrac

    df = ftrac.parse_cd_market_watch(data)
    return _load_credit_panel(store, meta, df, "credit_cd_ftrac", "CCIL F-TRAC")


def load_corp_yields(
    store: MarketStore, settings: Settings, meta: RawFileMeta, table: pd.DataFrame
) -> dict[str, Any]:
    from gsec_monitor.data import ftrac

    df = ftrac.normalize_corp_yields(table)
    src = str(table["source"].iloc[0]) if "source" in table.columns and len(table) else "manual"
    return _load_credit_panel(store, meta, df, "credit_corp_manual", src)
