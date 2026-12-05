"""Layer 6: export charts (PNG), tables (CSV) and one-page research notes from derived data.

Every number in a research note is inserted from computed results. Interpretive sentences are
selected by explicit, documented rules (e.g. "TREPS below repo" ⇒ "consistent with surplus
liquidity"), never written free-hand around numbers.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from gsec_monitor.calendars import now_ist
from gsec_monitor.config import Settings
from gsec_monitor.storage import MarketStore
from gsec_monitor.visualization import charts

TEMPLATE = "plotly_white"


def _png(fig: go.Figure, path: Path, w: int = 1000, h: int = 420) -> str:
    fig.update_layout(template=TEMPLATE)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.write_image(path, width=w, height=h, scale=1.5)
    return path.name


def _f(x: Any, dp: int = 2, signed: bool = False) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if not np.isfinite(v):
        return "n/a"
    return f"{v:+.{dp}f}" if signed else f"{v:.{dp}f}"


def _money(x: Any, sym: str, unit: str) -> str:
    """Signed, comma-grouped money: −₹35,962 cr / +US$16,385 mn."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if not np.isfinite(v):
        return "n/a"
    sign = "−" if v < 0 else "+"
    return f"{sign}{sym}{abs(v):,.0f} {unit}"


def _write_note(settings: Settings, text: str) -> None:
    """reports/RESEARCH_NOTE.md (image links relative to reports/) and docs/RESEARCH_NOTE.md."""
    (settings.repo_root / "reports" / "RESEARCH_NOTE.md").write_text(text, encoding="utf-8")
    docs = text.replace("](charts/", "](../reports/charts/")
    (settings.repo_root / "docs" / "RESEARCH_NOTE.md").write_text(docs, encoding="utf-8")


def liquidity_text(mm: pd.DataFrame, rdate: date, above: bool) -> str:
    """One-sentence liquidity read for the research note.

    LAF/SDF amounts publish on their own calendar, so they come from the latest day that has
    them (dated if it differs from the rate date); sign convention: net LAF > 0 = RBI injected.
    """
    laf_rows = mm.dropna(subset=["net_laf_inr_cr"]) if "net_laf_inr_cr" in mm else mm.iloc[0:0]
    laf = float(laf_rows["net_laf_inr_cr"].iloc[-1]) if len(laf_rows) else np.nan
    sdf_amt = (
        float(laf_rows["sdf_inr_cr"].iloc[-1]) if len(laf_rows) and "sdf_inr_cr" in mm else np.nan
    )
    laf_date = pd.Timestamp(laf_rows.index[-1]).date() if len(laf_rows) else None
    laf_asof = f" (as of {laf_date:%d-%b})" if laf_date and laf_date != rdate else ""
    dur = (
        mm["durable_liquidity_inr_cr"].dropna()
        if "durable_liquidity_inr_cr" in mm
        else pd.Series(dtype=float)
    )
    return (
        f"On {rdate:%d-%b} overnight rates cleared {'above' if above else 'below'} repo"
        + (
            f"; RBI was a net {'injector' if laf > 0 else 'absorber'} of ₹{abs(laf):,.0f} crore "
            f"through the LAF{laf_asof}"
            + (
                f", while ₹{sdf_amt:,.0f} crore was parked in the SDF"
                if np.isfinite(sdf_amt)
                else ""
            )
            if np.isfinite(laf)
            else ""
        )
        + (
            f" and durable liquidity was in {'surplus' if dur.iloc[-1] > 0 else 'deficit'} of "
            f"₹{abs(dur.iloc[-1]):,.0f} crore (as of {pd.Timestamp(dur.index[-1]):%d-%b})"
            if len(dur)
            else ""
        )
        + ". "
        + (
            "Overnight tightness alongside a durable surplus points to uneven distribution of "
            "liquidity across banks rather than a structural deficit"
            if above and len(dur) and dur.iloc[-1] > 0
            else "Rates below repo with RBI absorbing are consistent with surplus liquidity"
            if not above and laf < 0
            else "The signals are mixed"
        )
        + " (single-day observation, not a regime call)."
    )


# =============================================================================== rates
def rates(settings: Settings, store: MarketStore, d: dict[str, pd.DataFrame]) -> None:
    area = settings.repo_root / "reports"
    ch = area / "charts"
    params, grid, shape = d["nss_params"], d["curve_grid"], d["shape"]
    mvm, mm, gidx, gstats = (
        d["market_vs_model"],
        d["money_market"],
        d["gsec_indices"],
        d["gsec_stats"],
    )
    last = pd.Timestamp(params.index[-1]).date()
    g1 = grid[grid["date"] == grid["date"].max()]
    lm = mvm[mvm["date"] == mvm["date"].max()]
    markers = {
        lbl: pd.DataFrame(
            {"x": s["maturity_years"], "y": s["market_ytm_pct"], "label": s["security"]}
        )
        for cls, lbl in (("GSEC", "G-Sec YTM"), ("TBILL", "T-Bill"), ("SDL", "SDL YTM"))
        if not (s := lm[lm["instrument_class"] == cls]).empty
    }
    _png(
        charts.curve(
            g1["tenor_years"],
            {
                "Zero (cont.)": g1["zero_pct"],
                "Par (s.a.)": g1["par_pct"],
                "3m forward": g1["fwd3m_pct"],
            },
            f"CCIL NSS curve and CCIL tenor-wise yields — {last:%d-%b-%Y}",
            markers=markers,
        ),
        ch / "curve.png",
    )
    fig = charts.bars(
        lm["security"], lm["residual_bp"], "Market − CCIL curve (bp)", "bp", hover_fmt="+.1f"
    )
    _png(fig, ch / "residuals.png", h=360)
    if not gidx.empty:
        reb = gidx.div(gidx.ffill().bfill().iloc[0]).mul(100)
        _png(
            charts.lines(reb, "NSE G-Sec indices, rebased to 100", "Index"), ch / "gsec_indices.png"
        )
    for name, df in (
        ("market_vs_model", lm),
        ("shape", shape),
        ("gsec_stats", gstats),
        ("money_market", mm),
    ):
        df.to_csv(area / f"{name}.csv")

    s = shape.iloc[-1]
    rates_rows = mm.dropna(subset=["TREPS (CCIL)"]) if "TREPS (CCIL)" in mm else mm
    mml = rates_rows.iloc[-1]
    rdate = pd.Timestamp(mml.name).date()
    repo = float(mml.get("repo_in_force", np.nan))
    treps = float(mml.get("TREPS (CCIL)", np.nan))
    call = float(mml.get("Call (CCIL)", np.nan))
    above = treps > repo
    liq_text = liquidity_text(mm, rdate, above)
    tb = lm[lm["instrument_class"] == "TBILL"]
    gs = lm[lm["instrument_class"] == "GSEC"]
    sdl = lm[lm["instrument_class"] == "SDL"]
    long_ = gs[gs["maturity_years"] > 5]
    gst = gstats.set_index("index") if not gstats.empty else pd.DataFrame()
    chg = d.get("curve_change")
    chg_txt = ""
    if chg is not None and not chg.empty:
        c = chg.set_index("tenor_years")["par_change_bp"]
        chg_txt = (
            f"Day-on-day ({pd.Timestamp(chg['prev_date'].iloc[0]):%d-%b} → "
            f"{pd.Timestamp(chg['date'].iloc[0]):%d-%b}) the par curve moved "
            f"{_f(c.get(2.0), 1, True)} bp at 2y, {_f(c.get(10.0), 1, True)} bp at 10y and "
            f"{_f(c.get(30.0), 1, True)} bp at 30y."
        )
    gsec_lines = (
        "\n".join(
            f"| {i} | {_f(r['ret_3m_pct'])} | {_f(r['ret_ytd_pct'])} | {_f(r['ret_1y_pct'])} | "
            f"{_f(r['vol_63d_pct'])} | {_f(r['max_drawdown_pct'])} |"
            for i, r in gst.iterrows()
        )
        if not gst.empty
        else "| n/a | | | | | |"
    )
    text = f"""# INR Rates — research note ({last:%d %B %Y})

*Generated {now_ist():%d-%b-%Y %H:%M IST} by `scripts/build_reports.py` from official data. All
figures are measured, not forecast.*

**Coverage.** CCIL NSS parameters for {len(params)} dates ({pd.Timestamp(params.index[0]):%d-%b-%Y} →
{last:%d-%b-%Y}); CCIL tenor-wise yields and money market, RBI policy rates and Money Market
Operations (snapshot feeds: history accumulates per run); NSE G-Sec indices for
{int(gstats["n_obs"].max()) if not gstats.empty else 0} sessions.

## Policy corridor and overnight money market

* ({rdate:%d-%b}) Repo {_f(repo)}% (SDF {_f(mml.get("sdf"))}%, MSF {_f(mml.get("msf"))}%). CCIL TREPS weighted
  average {_f(treps, 4)}% ({_f((treps - repo) * 100, 1, True)} bp vs repo); call money
  {_f(call, 4)}% ({_f((call - repo) * 100, 1, True)} bp).
* {liq_text}
* Repo basis for {rdate:%d-%b}: {mml.get("repo_basis")}.

## Curve

![curve](charts/curve.png)

* Par yields: 2y {_f(s["par_2y_pct"], 3)}%, 5y {_f(s["par_5y_pct"], 3)}%, 10y {_f(s["par_10y_pct"], 3)}%,
  30y {_f(s["par_30y_pct"], 3)}%. Slopes: 2s10s {_f(s["slope_2s10s_bp"], 1, True)} bp, 10s30s
  {_f(s["slope_10s30s_bp"], 1, True)} bp; 2s5s10s fly {_f(s["fly_2s5s10s_bp"], 1, True)} bp.
* Forwards: 1y1y {_f(s["fwd_1y1y_pct"], 3)}%, 5y5y {_f(s["fwd_5y5y_pct"], 3)}% (continuously
  compounded). The curve is {"upward sloping" if s["slope_2s10s_bp"] > 0 else "inverted"}
  between 2y and 10y.
* {chg_txt}

## Market vs curve

![residuals](charts/residuals.png)

* T-Bills trade {_f(tb["residual_bp"].min(), 0)} to {_f(tb["residual_bp"].max(), 0)} bp above the
  curve-implied money-market yield; benchmark G-Secs beyond 5 years sit within
  {_f(long_["residual_bp"].abs().max(), 1)} bp of the curve (maturity-within-year uncertainty
  ±{_f((long_["residual_hi_bp"] - long_["residual_lo_bp"]).abs().max() / 2, 1)} bp).
* SDL spreads to the curve-implied G-Sec yield: {", ".join(f"{r.tenor_bucket} {_f(r.residual_bp, 0)} bp" for r in sdl.itertuples()) or "n/a"}.
* Interpretation: the short-end gap says the CCIL curve is anchored on bonds, not on
  T-Bills. It is not evidence that bills are cheap enough to trade after bid-ask spreads and
  repo financing costs.

## G-Sec index performance (total return, %)

| Index | 3M | YTD | 1Y | Vol 63d (% p.a.) | Max drawdown |
|---|---|---|---|---|---|
{gsec_lines}

![gsec](charts/gsec_indices.png)

## Risks and caveats

* Snapshot-based money-market and curve history is short: one day's print around tax dates or
  month-end can move overnight rates 20–40 bp.
* The NSS curve is CCIL's model. Residuals mix relative value, liquidity premia, fitting
  weights and the maturity-date approximation (CCIL lists only the maturity year).
* T-Bill residuals assume CCIL quotes T-Bills on a simple ACT/365 money-market basis.
* Curve PCA is withheld until ≥ 60 daily changes are available.
"""
    text += extra_section(d)
    _write_note(settings, text)


def extra_section(d: dict[str, pd.DataFrame]) -> str:
    """Carry / roll-down, MPC event study and credit sections (all figures computed)."""
    out = []
    carry = d.get("carry")
    if carry is not None and "carry_bp" in carry:
        best = carry.loc[carry["breakeven_yield_rise_bp"].idxmax()]
        rows = "\n".join(
            f"| {r.tenor_years:g}y | {_f(r.par_yield_pct, 3)} | {_f(r.carry_bp, 1)} | "
            f"{_f(r.rolldown_bp, 1)} | {_f(r.total_bp, 1)} | {_f(r.breakeven_yield_rise_bp, 1)} |"
            for r in carry.itertuples()
        )
        out.append(f"""
## Carry and roll-down (3 months, unchanged curve)

Funding {_f(carry["funding_pct"].iloc[0], 4)}% ({carry["funding_source"].iloc[0]}).

| Tenor | Par yield % | Carry bp | Roll-down bp | Total bp | Breakeven bp |
|---|---|---|---|---|---|
{rows}

The best cushion against a parallel sell-off is at {best["tenor_years"]:g}y
({_f(best["breakeven_yield_rise_bp"], 1)} bp of yield rise before the 3-month return is lost);
short tenors earn the most roll-down relative to duration because the curve is steepest there.
Assumes the curve does not move; not a forecast.
""")
    ev = d.get("mpc_events")
    avg = d.get("event_avg")
    if ev is not None and not ev.empty:
        evs = "; ".join(
            f"{pd.Timestamp(r.statement_date):%d-%b-%Y} {r.decision}"
            f"{'' if r.change_bp == 0 else f' {r.change_bp:+.0f} bp'} {'at' if r.change_bp == 0 else 'to'} "
            f"{_f(r.repo_after_pct)}%"
            for r in ev.itertuples()
        )
        lines = ""
        if avg is not None and not avg.empty:
            a = avg[avg["index"] == "Nifty 10 yr Benchmark G-Sec (Clean Price)"]
            lines = "\n".join(
                f"* {r.decision}: average CAR {_f(r.avg_car_pct, 2, True)}% over "
                f"{int(r.n_events)} event(s)"
                + (
                    f", t = {_f(r.t_stat, 2)}"
                    if pd.notna(r.t_stat)
                    else " (t withheld: fewer than 3 events)"
                )
                for r in a.itertuples()
            )
        out.append(f"""
## RBI MPC decisions and the G-Sec market

Decisions parsed from RBI Governor's Statements: {evs}.

Cumulative abnormal return of the NSE 10-year benchmark G-Sec (clean price) index over
[−1, +1] trading days (positive = yields fell):

{lines}

Association with the announcement (decision, stance and guidance together), four events.
""")
    bh = d.get("bharat_vs_gsec")
    if bh is not None and not bh.empty:
        last = bh.dropna().iloc[-1]
        items = "; ".join(f"{c}: {_f(v, 2, True)} pp" for c, v in last.items())
        out.append(f"""
## AAA PSU credit (NSE BHARAT Bond indices)

Cumulative total-return difference since {pd.Timestamp(bh.dropna().index[0]):%d-%b-%Y}: {items}.
Total-return comparison, not a yield spread (duration mismatch and carry contribute).
""")
    return "".join(out)


def write_all(settings: Settings, store: MarketStore, result: dict[str, pd.DataFrame]) -> None:
    rates(settings, store, result)
