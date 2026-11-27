"""Rates-monitor pipeline: CCIL curve, market-vs-model residuals, money market, G-Sec indices.

Outputs (``data/processed/derived/gsec_monitor``):

* ``nss_params``       daily CCIL NSS parameters (date-indexed)
* ``curve_grid``       zero / par / 3m-forward curves on a 0.25y grid for every NSS date
* ``shape``            daily slope / butterfly / forward metrics
* ``curve_change``     latest vs previous NSS date by key tenor (bp)
* ``market_vs_model``  CCIL tenor-wise yields vs yields implied by the CCIL NSS curve (bp)
* ``money_market``     overnight rates, volumes, corridor and spreads to repo, by date
* ``gsec_indices``     NSE G-Sec index levels (wide) and ``gsec_stats`` summary table
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from gsec_monitor.analytics import curves as C
from gsec_monitor.analytics.carry import carry_rolldown
from gsec_monitor.analytics.credit import bucket_spreads, relative_performance, spreads_to_curve
from gsec_monitor.analytics.event_study import event_study, windows_table
from gsec_monitor.analytics.rates import corridor_position, money_market_yield_to_continuous
from gsec_monitor.analytics.timeseries import (
    drawdown,
    log_returns,
    period_return,
    rolling_vol,
    trading_days_per_year,
)
from gsec_monitor.config import Settings
from gsec_monitor.errors import InsufficientDataError
from gsec_monitor.logging import get_logger
from gsec_monitor.storage import MarketStore
from gsec_monitor.storage import derived as D

log = get_logger("gsec_monitor.pipeline")
PROJECT = "gsec_monitor"
COMPOUNDING: C.Compounding = "continuous"
GRID = np.round(np.arange(0.25, 30.0001, 0.25), 2)


def nss_params(store: MarketStore) -> pd.DataFrame:
    ids = [f"CCIL.ZCYC.{c}" for c in ("BETA0", "BETA1", "BETA2", "BETA3", "TAU1", "TAU2")]
    w = store.wide(ids)
    if w.empty:
        return w
    w.columns = [c.rsplit(".", 1)[-1].lower() for c in w.columns]
    return w.dropna()


def curve_grid(params: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for d, r in params.iterrows():
        p = C.NSSParams.from_mapping(r)
        zero = C.nss_zero(GRID, p)
        par = C.par_yield(GRID, p, compounding=COMPOUNDING)
        fwd = C.forward_rate(GRID, GRID + 0.25, p, COMPOUNDING)
        rows.append(
            pd.DataFrame(
                {"date": d, "tenor_years": GRID, "zero_pct": zero, "par_pct": par, "fwd3m_pct": fwd}
            )
        )
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def shape_history(params: pd.DataFrame) -> pd.DataFrame:
    rows = {
        d: C.curve_shape_metrics(C.NSSParams.from_mapping(r), COMPOUNDING)
        for d, r in params.iterrows()
    }
    return pd.DataFrame.from_dict(rows, orient="index")


def _attrs(a: object) -> dict[str, Any]:
    if isinstance(a, str):
        try:
            return dict(json.loads(a))
        except json.JSONDecodeError:
            return {}
    return a if isinstance(a, dict) else {}


def market_vs_model(store: MarketStore, params: pd.DataFrame) -> pd.DataFrame:
    """CCIL tenor-wise YTMs against the same day's CCIL NSS curve.

    T-Bills: exact maturity; model zero converted to the money-market basis (assumed for
    CCIL T-Bill yields). G-Secs: maturity date is not in the CCIL table (only the year), so the
    model YTM is computed for a 30-Jun maturity with a range for 1-Jan / 31-Dec. SDLs: spread to
    the model G-Sec YTM of a bond with the SDL's coupon and maturity year.
    """
    obs = store.observations(like="CCIL.YTM.%")
    if obs.empty or params.empty:
        return pd.DataFrame()
    obs["date"] = pd.to_datetime(obs["observation_date"])
    pidx = {pd.Timestamp(d): C.NSSParams.from_mapping(r) for d, r in params.iterrows()}
    rows = []
    for r in obs.itertuples(index=False):
        p = pidx.get(r.date)
        if p is None:
            continue
        a = _attrs(r.attributes)
        cls = r.series_id.split(".")[2]
        obs_d: date = r.date.date()
        base = {
            "date": r.date,
            "series_id": r.series_id,
            "instrument_class": cls,
            "tenor_bucket": a.get("tenor_bucket"),
            "security": a.get("security"),
            "market_ytm_pct": r.value,
        }
        if cls == "TBILL" and a.get("maturity_date"):
            mat = date.fromisoformat(str(a["maturity_date"]))
            days = (mat - obs_d).days
            t = days / 365
            z = float(C.nss_zero([t], p)[0])
            model_mm = (np.exp(z / 100 * t) - 1) * 365 / days * 100
            mkt_cont = float(money_market_yield_to_continuous(r.value, days))
            rows.append(
                {
                    **base,
                    "maturity_years": t,
                    "model_ytm_pct": model_mm,
                    "residual_bp": (r.value - model_mm) * 100,
                    "residual_lo_bp": np.nan,
                    "residual_hi_bp": np.nan,
                    "market_zero_cont_pct": mkt_cont,
                    "model_zero_cont_pct": z,
                    "basis": "money-market yield, exact maturity",
                }
            )
        elif cls in ("GSEC", "SDL") and a.get("maturity_year") and a.get("coupon_pct") is not None:
            yr = int(a["maturity_year"])
            cpn = float(a["coupon_pct"])
            res = {}
            for tag, mm in (
                ("lo", date(yr, 1, 1)),
                ("mid", date(yr, 6, 30)),
                ("hi", date(yr, 12, 31)),
            ):
                t = (mm - obs_d).days / 365
                if t <= 0.1:
                    continue
                y = C.bond_ytm(C.bond_price(cpn, t, p, compounding=COMPOUNDING), cpn, t)
                res[tag] = (t, y)
            if "mid" not in res:
                continue
            t_mid, y_mid = res["mid"]
            resid = [(r.value - res[k][1]) * 100 for k in ("lo", "hi") if k in res]
            rows.append(
                {
                    **base,
                    "maturity_years": t_mid,
                    "model_ytm_pct": y_mid,
                    "residual_bp": (r.value - y_mid) * 100,
                    "residual_lo_bp": min(resid) if resid else np.nan,
                    "residual_hi_bp": max(resid) if resid else np.nan,
                    "market_zero_cont_pct": np.nan,
                    "model_zero_cont_pct": np.nan,
                    "basis": (
                        "SDL spread to model G-Sec of same coupon/year"
                        if cls == "SDL"
                        else "semi-annual YTM, maturity year only"
                    ),
                }
            )
    return pd.DataFrame(rows)


MM_SEGMENTS = {
    "CCIL.MM.CALL.WAVG": "Call (CCIL)",
    "CCIL.MM.TREP.WAVG": "TREPS (CCIL)",
    "CCIL.MM.BASKET_REPO.WAVG": "Basket repo (CCIL)",
    "CCIL.MM.SPECIAL_REPO.WAVG": "Special repo (CCIL)",
    "RBI.MMO.CALL.WAVG": "Call (RBI MMO)",
    "RBI.MMO.TREPS.WAVG": "TREPS (RBI MMO)",
    "RBI.MMO.MARKET_REPO.WAVG": "Market repo (RBI MMO)",
    "RBI.MMO.OVERNIGHT_TOTAL.WAVG": "Overnight WAR (RBI MMO)",
}
MM_VOLUMES = {
    "CCIL.MM.CALL.VOLUME": "Call",
    "CCIL.MM.TREP.VOLUME": "TREPS",
    "CCIL.MM.BASKET_REPO.VOLUME": "Basket repo",
    "CCIL.MM.SPECIAL_REPO.VOLUME": "Special repo",
}
POLICY = {
    "RBI.POLICY.REPO": "repo",
    "RBI.POLICY.SDF": "sdf",
    "RBI.POLICY.MSF": "msf",
    "RBI.MMO.SDF.RATE": "sdf_mmo",
    "RBI.MMO.MSF.RATE": "msf_mmo",
}
LIQUIDITY = {
    "RBI.MMO.NET_LIQ_TOTAL": "net_laf_inr_cr",
    "RBI.MMO.SDF.AMOUNT": "sdf_inr_cr",
    "RBI.MMO.MSF.AMOUNT": "msf_inr_cr",
    "RBI.MMO.NET_DURABLE_LIQUIDITY": "durable_liquidity_inr_cr",
}


def money_market(store: MarketStore) -> pd.DataFrame:
    ids = list(MM_SEGMENTS) + list(MM_VOLUMES) + list(POLICY) + list(LIQUIDITY)
    w = store.wide(ids)
    if w.empty:
        return w
    rename = {
        **MM_SEGMENTS,
        **{k: f"vol_{v}" for k, v in MM_VOLUMES.items()},
        **POLICY,
        **LIQUIDITY,
    }
    w = w.rename(columns=rename)
    # Policy corridor. A policy rate is a regime variable: it stays in force until RBI changes
    # it, so the observed rate is carried forward (step function) - never interpolated.
    # Homepage snapshot = rate in force on its retrieval date; MMO release = SDF/MSF on its
    # as-on date. Before the first homepage observation, repo is inferred as the midpoint of
    # the MMO's SDF/MSF (RBI sets the corridor symmetric at repo +/- 25 bp), and labelled.
    for k in ("sdf", "msf"):
        if f"{k}_mmo" in w:
            w[k] = w[k].combine_first(w[f"{k}_mmo"]) if k in w else w[f"{k}_mmo"]
    w = w.sort_index()
    observed = w["repo"] if "repo" in w else pd.Series(np.nan, index=w.index)
    carried = observed.ffill()
    basis = pd.Series(None, index=w.index, dtype=object)
    basis[observed.notna()] = "RBI homepage (observed)"
    basis[observed.isna() & carried.notna()] = "carried forward from last observation"
    if {"sdf", "msf"} <= set(w.columns):
        mid = (w["sdf"] + w["msf"]) / 2
        use_mid = carried.isna() & mid.notna()
        carried = carried.where(~use_mid, mid)
        basis = basis.where(~use_mid, "inferred: SDF/MSF corridor midpoint (MMO)")
    for k in ("sdf", "msf"):
        if k in w:
            w[k] = w[k].ffill()
    w["repo_in_force"] = carried
    w["repo_basis"] = basis
    for col in MM_SEGMENTS.values():
        if col in w:
            w[f"{col} − repo (bp)"] = (w[col] - w["repo_in_force"]) * 100
    if {"TREPS (CCIL)", "sdf", "msf"} <= set(w.columns):
        w["treps_corridor_position"] = [
            corridor_position(a, b, c)
            for a, b, c in zip(w["TREPS (CCIL)"], w["sdf"], w["msf"], strict=True)
        ]
    return w.sort_index()


GSEC_INDEX_SLUGS = [
    "NIFTY_4_8_YR_G_SEC_INDEX",
    "NIFTY_8_13_YR_G_SEC",
    "NIFTY_11_15_YR_G_SEC_INDEX",
    "NIFTY_15_YR_AND_ABOVE_G_SEC_INDEX",
    "NIFTY_COMPOSITE_G_SEC_INDEX",
    "NIFTY_10_YR_BENCHMARK_G_SEC",
    "NIFTY_10_YR_BENCHMARK_G_SEC_CLEAN_PRICE",
]


def gsec_indices(store: MarketStore) -> tuple[pd.DataFrame, pd.DataFrame]:
    ids = [f"NSE.IDX.{s}.CLOSE" for s in GSEC_INDEX_SLUGS]
    w = store.wide(ids)
    if w.empty:
        return w, pd.DataFrame()
    cat = store.series_catalog().set_index("series_id")["description"]
    names = {c: str(cat.get(c, c)).split(" — ")[0] for c in w.columns}
    w = w.rename(columns=names)
    ann = trading_days_per_year(pd.DatetimeIndex(w.index))
    stats = []
    for c in w.columns:
        s = w[c].dropna()
        if len(s) < 25:
            continue
        r = log_returns(s)
        ytd = s[s.index >= pd.Timestamp(s.index[-1].year, 1, 1)]
        stats.append(
            {
                "index": c,
                "last": s.iloc[-1],
                "as_of": s.index[-1].date(),
                "ret_1m_pct": period_return(s, 21),
                "ret_3m_pct": period_return(s, 63),
                "ret_6m_pct": period_return(s, 126),
                "ret_ytd_pct": (s.iloc[-1] / ytd.iloc[0] - 1) * 100 if len(ytd) > 1 else np.nan,
                "ret_1y_pct": period_return(s, 250),
                "vol_63d_pct": float(rolling_vol(r, 63, ann).iloc[-1]),
                "max_drawdown_pct": float(drawdown(s).min()),
                "n_obs": len(s),
            }
        )
    return w, pd.DataFrame(stats)


# ----------------------------------------------------------------------------- carry
FUNDING_PRIORITY = ["CCIL.MM.TREP.WAVG", "RBI.MMO.TREPS.WAVG", "CCIL.MM.CALL.WAVG"]


def funding_rate(store: MarketStore, on: date) -> tuple[float, str] | None:
    """Overnight funding rate observed on/before ``on`` (no back-fill from later dates)."""
    obs = store.observations(FUNDING_PRIORITY, end=on)
    for sid in FUNDING_PRIORITY:
        g = obs[obs["series_id"] == sid]
        if not g.empty:
            r = g.sort_values("observation_date").iloc[-1]
            return float(r["value"]), f"{sid} ({pd.Timestamp(r['observation_date']):%d-%b-%Y})"
    return None


def carry_table(store: MarketStore, params: pd.DataFrame) -> pd.DataFrame:
    d = pd.Timestamp(params.index[-1]).date()
    f = funding_rate(store, d)
    if f is None:
        return pd.DataFrame({"status": [f"no overnight funding rate on/before {d}"]})
    out = carry_rolldown(C.NSSParams.from_mapping(params.iloc[-1]), f[0], 0.25)
    return out.assign(curve_date=d, funding_source=f[1], horizon_years=0.25)


# ----------------------------------------------------------------------------- MPC events
def mpc_events(store: MarketStore) -> pd.DataFrame:
    obs = store.observations(["RBI.MPC.CHANGE_BP", "RBI.MPC.REPO_AFTER"])
    if obs.empty:
        return pd.DataFrame()
    w = obs.pivot_table(
        index="observation_date", columns="series_id", values="value", aggfunc="last"
    )
    attrs = (
        obs[obs["series_id"] == "RBI.MPC.CHANGE_BP"]
        .set_index("observation_date")["attributes"]
        .map(_attrs)
    )
    ev = pd.DataFrame(
        {
            "statement_date": [pd.Timestamp(d).date() for d in w.index],
            "change_bp": w["RBI.MPC.CHANGE_BP"].to_numpy(),
            "repo_after_pct": w["RBI.MPC.REPO_AFTER"].to_numpy(),
            "decision": [attrs.get(d, {}).get("decision") for d in w.index],
            "stance": [attrs.get(d, {}).get("stance") for d in w.index],
            "source_url": [attrs.get(d, {}).get("url") for d in w.index],
        }
    )
    return ev.sort_values("statement_date").reset_index(drop=True)


# ----------------------------------------------------------------------------- credit
BHARAT_PAIRS = [
    ("Nifty BHARAT Bond Index - April 2033", "Nifty 4-8 yr G-Sec Index"),
    ("Nifty BHARAT Bond Index - April 2031", "Nifty 4-8 yr G-Sec Index"),
]


def credit_outputs(store: MarketStore, params: pd.DataFrame) -> dict[str, pd.DataFrame]:
    quotes = [store.read_panel(n) for n in ("credit_cd_ftrac", "credit_corp_manual")]
    q = (
        pd.concat([x for x in quotes if not x.empty], ignore_index=True)
        if any(not x.empty for x in quotes)
        else pd.DataFrame()
    )
    out: dict[str, pd.DataFrame] = {}
    if not q.empty:
        q["date"] = pd.to_datetime(q["date"]).dt.date
        spreads = spreads_to_curve(q, params)
        out["credit_spreads"] = spreads
        out["credit_buckets"] = bucket_spreads(spreads)
    ids = [
        f"NSE.IDX.{s}.CLOSE"
        for s in (
            "NIFTY_BHARAT_BOND_INDEX_APRIL_2033",
            "NIFTY_BHARAT_BOND_INDEX_APRIL_2031",
            "NIFTY_4_8_YR_G_SEC_INDEX",
        )
    ]
    lv = store.wide(ids)
    if not lv.empty:
        cat = store.series_catalog().set_index("series_id")["description"]
        lv = lv.rename(columns={c: str(cat.get(c, c)).split(" — ")[0] for c in lv.columns})
        frames = []
        for credit_col, govt_col in BHARAT_PAIRS:
            if {credit_col, govt_col} <= set(lv.columns):
                rp = relative_performance(lv, credit_col, govt_col)
                frames.append(
                    rp[["excess_pp"]].rename(
                        columns={"excess_pp": f"{credit_col.split(' - ')[-1]} vs {govt_col}"}
                    )
                )
        if frames:
            out["bharat_vs_gsec"] = pd.concat(frames, axis=1, sort=True)
    return out


EXPORT_TENORS = (0.0833, 0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 20, 30)


def risk_free_curve(store: MarketStore, params: pd.DataFrame) -> pd.DataFrame:
    """Daily zero curve for downstream consumers (e.g. nifty-options-volatility-lab).

    Schema (documented in docs/DATA_DICTIONARY.md): date, tenor_years, zero_pct (continuously
    compounded, ACT/365), discount_factor, compounding, curve_model, source. ``source`` is the
    source label of the underlying observations, so synthetic test data stays labelled.
    """
    src = store.observations(["CCIL.ZCYC.BETA0"])
    src_by_date = {
        pd.Timestamp(d): s for d, s in zip(src["observation_date"], src["source"], strict=True)
    }
    rows = []
    t = np.asarray(EXPORT_TENORS, dtype=float)
    for d, r in params.iterrows():
        p = C.NSSParams.from_mapping(r)
        z = C.nss_zero(t, p)
        rows.append(
            pd.DataFrame(
                {
                    "date": pd.Timestamp(d),
                    "tenor_years": t,
                    "zero_pct": z,
                    "discount_factor": np.exp(-z / 100 * t),
                    "compounding": "continuous",
                    "curve_model": "CCIL NSS",
                    "source": src_by_date.get(pd.Timestamp(d), "unknown"),
                }
            )
        )
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def export_risk_free_curve(settings: Settings, curve: pd.DataFrame) -> Path:
    out = settings.processed_dir / "exports"
    out.mkdir(parents=True, exist_ok=True)
    curve.to_parquet(out / "risk_free_curve.parquet", index=False)
    curve.to_csv(out / "risk_free_curve.csv", index=False)
    return out / "risk_free_curve.parquet"


def build(store: MarketStore, settings: Settings) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    params = nss_params(store)
    out["nss_params"] = params
    if not params.empty:
        out["curve_grid"] = curve_grid(params)
        out["risk_free_curve"] = risk_free_curve(store, params)
        export_risk_free_curve(settings, out["risk_free_curve"])
        out["shape"] = shape_history(params)
        if len(params) >= 2:
            today, prev = params.iloc[-1], params.iloc[-2]
            chg = C.curve_change_bp(
                C.NSSParams.from_mapping(today),
                C.NSSParams.from_mapping(prev),
                compounding=COMPOUNDING,
            )
            chg["date"], chg["prev_date"] = params.index[-1], params.index[-2]
            out["curve_change"] = chg
        risk = [
            {
                "tenor_years": t,
                **C.par_bond_risk(
                    t, C.NSSParams.from_mapping(params.iloc[-1]), compounding=COMPOUNDING
                ),
            }
            for t in (1, 2, 3, 5, 7, 10, 15, 20, 30)
        ]
        out["par_risk"] = pd.DataFrame(risk)
        try:
            cur = C.curve_history(params, kind="par", compounding=COMPOUNDING)
            pca = C.curve_pca(cur)
            out["pca_loadings"] = pca["loadings"]
        except InsufficientDataError as exc:
            out["pca_status"] = pd.DataFrame({"status": [str(exc)]})
        out["carry"] = carry_table(store, params)
    out["market_vs_model"] = market_vs_model(store, params)
    out["money_market"] = money_market(store)
    levels, stats = gsec_indices(store)
    out["gsec_indices"] = levels
    out["gsec_stats"] = stats
    events = mpc_events(store)
    out["mpc_events"] = events
    if not events.empty and not levels.empty:
        try:
            per_event, avg = event_study(levels, events)
            out["event_cars"], out["event_avg"] = per_event, avg
            out["event_windows"] = windows_table(levels, events)
        except InsufficientDataError as exc:
            out["event_status"] = pd.DataFrame({"status": [str(exc)]})
    if not params.empty:
        out.update(credit_outputs(store, params))
    for name, df in out.items():
        D.save(settings, PROJECT, name, df)
    log.info("built", **{k: len(v) for k, v in out.items()})
    return out
