"""INR Rates Monitor — Streamlit terminal. Layout only; numbers come from gsec_monitor.pipeline.

Run:  uv run streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from gsec_monitor.visualization import app_support as A
from gsec_monitor.visualization import charts, ui
from gsec_monitor.visualization import formatting as fmt

HERE = Path(__file__).parent
P = "gsec_monitor"

ui.page_setup(
    "INR Rates Monitor · policy corridor, money market and G-Sec curve",
    "RBI policy & liquidity · CCIL money market, tenor-wise yields and NSS zero curve · "
    "NSE G-Sec indices",
)
ui.freshness_banner(
    A.freshness_rows(
        (
            ("CCIL curve", "CCIL.ZCYC."),
            ("CCIL money market", "CCIL.MM."),
            ("RBI MMO", "RBI.MMO."),
            ("RBI policy", "RBI.POLICY."),
            ("NSE G-Sec indices", "NSE.IDX.NIFTY_10_YR"),
        )
    )
)

d = A.require(
    P,
    [
        "nss_params",
        "curve_grid",
        "shape",
        "market_vs_model",
        "money_market",
        "gsec_indices",
        "gsec_stats",
    ],
)
params, grid, shape = d["nss_params"], d["curve_grid"], d["shape"]
mvm, mm, gidx, gstats = d["market_vs_model"], d["money_market"], d["gsec_indices"], d["gsec_stats"]
chg = A.derived(P, "curve_change")
risk = A.derived(P, "par_risk")
pca_status = A.derived(P, "pca_status")

last_d = pd.Timestamp(params.index[-1])
shp = shape.iloc[-1]
shp_prev = shape.iloc[-2] if len(shape) > 1 else None
mm_last = mm.ffill().iloc[-1] if not mm.empty else pd.Series(dtype=float)


def mmv(col: str) -> float:
    return float(mm_last[col]) if col in mm_last and pd.notna(mm_last[col]) else float("nan")


def d_bp(col: str) -> tuple[str, int]:
    if shp_prev is None:
        return "", 0
    v = (shp[col] - shp_prev[col]) * (1 if col.endswith("_bp") else 100)
    return f"{v:+.1f} bp d/d", (1 if v > 0 else -1 if v < 0 else 0)


repo = mmv("repo_in_force")
mm_rates = mm.dropna(subset=[c for c in ["TREPS (CCIL)"] if c in mm])
rate_row = mm_rates.iloc[-1] if not mm_rates.empty else mm_last
rate_date = pd.Timestamp(rate_row.name).date() if not mm_rates.empty else None
repo_on_rate_date = float(rate_row.get("repo_in_force", repo))
treps = float(rate_row.get("TREPS (CCIL)", float("nan")))
call = float(rate_row.get("Call (CCIL)", float("nan")))
tb91 = mvm[(mvm["date"] == mvm["date"].max()) & (mvm["tenor_bucket"] == "91D")]["market_ytm_pct"]
ui.kpi_strip(
    [
        ui.KPI(
            "Policy repo", fmt.pct(repo), f"SDF {fmt.pct(mmv('sdf'))} · MSF {fmt.pct(mmv('msf'))}"
        ),
        ui.KPI(
            "TREPS w.avg (CCIL)",
            fmt.pct(treps, 4),
            fmt.bp((treps - repo_on_rate_date) * 100) + " vs repo",
            -1 if treps < repo_on_rate_date else 1,
        ),
        ui.KPI(
            "Call w.avg (CCIL)",
            fmt.pct(call, 4),
            fmt.bp((call - repo_on_rate_date) * 100) + " vs repo",
            -1 if call < repo_on_rate_date else 1,
        ),
        ui.KPI(
            "Net LAF (RBI)",
            fmt.inr_cr(mmv("net_laf_inr_cr"), signed=True),
            "+ injection / − absorption",
        ),
        ui.KPI("91D T-Bill (CCIL)", fmt.pct(float(tb91.iloc[0]) if len(tb91) else None, 4)),
        ui.KPI("10Y par (NSS)", fmt.pct(shp["par_10y_pct"], 3), *d_bp("par_10y_pct")),
        ui.KPI("2s10s (par)", fmt.bp(shp["slope_2s10s_bp"]), *d_bp("slope_2s10s_bp")),
        ui.KPI("10s30s (par)", fmt.bp(shp["slope_10s30s_bp"]), *d_bp("slope_10s30s_bp")),
        ui.KPI("5y5y fwd", fmt.pct(shp["fwd_5y5y_pct"], 3), *d_bp("fwd_5y5y_pct")),
    ]
)

tabs = st.tabs(
    [
        "Curve",
        "Market vs model",
        "Money market",
        "G-Sec indices",
        "Methodology",
        "Data quality",
        "Carry & roll-down",
        "Policy events",
        "Credit",
    ]
)

with tabs[0]:
    a, b = st.columns([1.5, 1])
    with a:
        dates = sorted(grid["date"].unique())
        g1 = grid[grid["date"] == dates[-1]]
        series = {
            f"Zero {pd.Timestamp(dates[-1]):%d-%b}": g1["zero_pct"],
            f"Par {pd.Timestamp(dates[-1]):%d-%b}": g1["par_pct"],
            "3m forward": g1["fwd3m_pct"],
        }
        if len(dates) > 1:
            g0 = grid[grid["date"] == dates[-2]]
            series[f"Par {pd.Timestamp(dates[-2]):%d-%b}"] = g0["par_pct"].to_numpy()
        lm = mvm[mvm["date"] == mvm["date"].max()]
        markers = {}
        for cls, lbl in (
            ("GSEC", "G-Sec YTM (CCIL)"),
            ("TBILL", "T-Bill yield (CCIL)"),
            ("SDL", "SDL YTM (CCIL)"),
        ):
            s = lm[lm["instrument_class"] == cls]
            if not s.empty:
                markers[lbl] = pd.DataFrame(
                    {"x": s["maturity_years"], "y": s["market_ytm_pct"], "label": s["security"]}
                )
        fig = charts.curve(
            g1["tenor_years"],
            series,
            f"CCIL NSS curve — {last_d:%d-%b-%Y}",
            markers=markers,
            height=430,
        )
        ui.chart(fig, "curve")
        ui.note(
            "Zero and forward rates are continuously compounded (empirically the best fit to "
            "CCIL's benchmark yields; see Methodology). Par yields are semi-annual coupon "
            "rates of a bond priced at par on the curve. G-Sec markers are placed at mid-year "
            "of the maturity year because CCIL's table gives only the year."
        )
    with b:
        if chg is not None and not chg.empty:
            ui.chart(
                charts.bars(
                    [f"{t:g}y" for t in chg["tenor_years"]],
                    chg["par_change_bp"],
                    f"Par-curve change {pd.Timestamp(chg['prev_date'].iloc[0]):%d-%b}"
                    f" → {pd.Timestamp(chg['date'].iloc[0]):%d-%b}",
                    "Change (bp)",
                    hover_fmt="+.1f",
                    height=260,
                ),
                "chg",
            )
        if risk is not None:
            st.markdown("**Par-bond risk on today's curve** (per ₹100 face)")
            st.dataframe(
                risk.rename(
                    columns={
                        "tenor_years": "tenor (y)",
                        "par_yield_pct": "par yield (%)",
                        "dv01_per_100": "DV01 (₹)",
                        "modified_duration": "mod. duration",
                    }
                )
                .drop(columns=["price"])
                .round(4),
                hide_index=True,
                width="stretch",
            )
        st.markdown("**Curve shape history (NSS dates loaded)**")
        st.dataframe(shape.round(3).tail(10), width="stretch")
        if pca_status is not None:
            ui.note(
                f"Curve PCA: {pca_status['status'].iloc[0]}. CCIL's page shows two days; "
                "history accumulates with each daily run or via a CCIL Excel export "
                "dropped into data/raw/ccil/manual/inbox/."
            )

with tabs[1]:
    lm = mvm[mvm["date"] == mvm["date"].max()].copy()
    st.markdown(
        f"**CCIL tenor-wise indicative yields vs the CCIL NSS curve — "
        f"{pd.Timestamp(lm['date'].iloc[0]):%d-%b-%Y}**"
    )
    fig = go.Figure(
        go.Bar(
            x=lm["security"],
            y=lm["residual_bp"],
            error_y={
                "type": "data",
                "symmetric": False,
                "array": (lm["residual_hi_bp"] - lm["residual_bp"]).abs().fillna(0),
                "arrayminus": (lm["residual_bp"] - lm["residual_lo_bp"]).abs().fillna(0),
            },
            marker_color=[charts.NEG if v > 0 else charts.POS for v in lm["residual_bp"]],
            hovertemplate="%{x}: %{y:+.1f} bp<extra></extra>",
        )
    )
    charts.base_layout(
        fig,
        "Market − model (bp). Error bars: maturity anywhere in the year",
        "Residual (bp)",
        None,
        340,
        legend=False,
    )
    ui.chart(fig, "resid")
    show = lm[
        [
            "instrument_class",
            "tenor_bucket",
            "security",
            "maturity_years",
            "market_ytm_pct",
            "model_ytm_pct",
            "residual_bp",
            "residual_lo_bp",
            "residual_hi_bp",
            "basis",
        ]
    ]
    st.dataframe(show.round(3), hide_index=True, width="stretch")
    ui.note(
        "Positive residual = the security yields more than the CCIL curve implies (trades "
        "cheap to the curve). Residuals mix genuine relative value with liquidity premia, "
        "the curve-fitting sample (T-Bills and illiquid bonds may be down-weighted), unknown "
        "exact maturity dates and the T-Bill yield-basis assumption. They are descriptive and "
        "are not trade recommendations; executing would face bid-ask spreads, NDS-OM lot "
        "sizes and financing costs."
    )
    ui.download_csv(show, "Export residuals (CSV)", "market_vs_model.csv")

with tabs[2]:
    seg_cols = [
        c
        for c in [
            "TREPS (CCIL)",
            "Call (CCIL)",
            "Basket repo (CCIL)",
            "Special repo (CCIL)",
            "Overnight WAR (RBI MMO)",
        ]
        if c in mm
    ]
    fig = charts.lines(
        mm,
        "Overnight rates vs the LAF corridor",
        "Rate (%)",
        [c for c in [*seg_cols, "repo_in_force", "sdf", "msf"] if c in mm],
        {"repo_in_force": "Policy repo", "sdf": "SDF (floor)", "msf": "MSF (ceiling)"},
        height=360,
        hover_fmt=".3f",
    )
    for tr in fig.data:
        if tr.name in ("Policy repo", "SDF (floor)", "MSF (ceiling)"):
            tr.update(line={"dash": "dash", "width": 1.2}, mode="lines+markers")
        else:
            tr.update(mode="lines+markers")
    ui.chart(fig, "corridor")
    a, b = st.columns(2)
    with a:
        last_row = mm_rates.iloc[-1] if not mm_rates.empty else mm.ffill().iloc[-1]
        rows = [
            {
                "segment": c,
                "rate (%)": last_row[c],
                "spread to repo (bp)": (last_row[c] - last_row["repo_in_force"]) * 100,
            }
            for c in [*seg_cols, "Call (RBI MMO)", "TREPS (RBI MMO)", "Market repo (RBI MMO)"]
            if c in last_row and pd.notna(last_row[c])
        ]
        st.dataframe(pd.DataFrame(rows).round(3), hide_index=True, width="stretch")
        if "treps_corridor_position" in mm and pd.notna(last_row.get("treps_corridor_position")):
            ui.note(
                f"TREPS sits at {last_row['treps_corridor_position'] * 100:.0f}% of the "
                "SDF→MSF corridor (0% = floor, 100% = ceiling)."
            )
    with b:
        vols = [c for c in mm.columns if c.startswith("vol_")]
        if vols:
            v = mm[vols].dropna(how="all").iloc[-1]
            ui.chart(
                charts.bars(
                    [c.removeprefix("vol_") for c in vols],
                    v.to_numpy(),
                    "Overnight volumes, latest (CCIL)",
                    "Volume (₹ crore)",
                    signed_colors=False,
                    height=260,
                ),
                "vols",
            )
    liq = [c for c in ["net_laf_inr_cr", "sdf_inr_cr", "msf_inr_cr"] if c in mm]
    if liq:
        st.dataframe(mm[liq].dropna(how="all").tail(10).round(0), width="stretch")
        ui.note(
            "RBI sign convention: net LAF > 0 means RBI injected liquidity (system deficit); "
            "< 0 means it absorbed (surplus)."
        )

with tabs[3]:
    if not gidx.empty:
        rebased = gidx.div(gidx.ffill().bfill().iloc[0]).mul(100)
        ui.chart(
            charts.lines(
                rebased,
                "NSE G-Sec indices (total return; clean-price where labelled), rebased to 100",
                "Index (start = 100)",
                height=360,
            ),
            "gidx",
        )
        st.dataframe(gstats.round(2), hide_index=True, width="stretch")
        long_ = "Nifty 15 yr and above G-Sec Index"
        short_ = "Nifty 4-8 yr G-Sec Index"
        if {long_, short_} <= set(gidx.columns):
            rel = gidx[long_] / gidx[short_]
            rel = rel / rel.dropna().iloc[0] * 100
            ui.chart(
                charts.lines(
                    rel.to_frame("15y+ ÷ 4-8y (rebased)"),
                    "Long-end vs belly relative total return",
                    "Ratio (start = 100)",
                    height=260,
                ),
                "rel",
            )
            ui.note(
                "Rising ratio = long bonds outperformed the 4-8y bucket (flattening and/or "
                "the long end's higher duration in a rally). It is a duration-unadjusted "
                "performance comparison, not a pure curve trade."
            )

with tabs[4]:
    ui.markdown_file(HERE / "docs" / "METHODOLOGY.md")
with tabs[5]:
    f, v, fr, raw = A.dq_tables(
        (
            "ccil_zcyc",
            "ccil_tenor_yields",
            "ccil_money_market",
            "rbi_mmo",
            "rbi_policy_rates",
            "rbi_mpc",
            "ftrac_cd",
            "nse_index_close",
        ),
        ("CCIL.ZCYC", "CCIL.YTM", "CCIL.MM", "RBI.", "NSE.IDX.NIFTY_10"),
    )
    ui.data_quality_section(f, v, fr, raw)


# ------------------------------------------------------------------------------ carry
with tabs[6]:
    carry = A.derived(P, "carry")
    if carry is None or "status" in carry:
        st.info(carry["status"].iloc[0] if carry is not None else "Carry table not built yet.")
    else:
        c0 = carry.iloc[0]
        st.markdown(
            f"**3-month carry and roll-down of par G-Secs**, CCIL curve of "
            f"{pd.Timestamp(c0['curve_date']):%d-%b-%Y}, financed at {c0['funding_pct']:.4f}% "
            f"({c0['funding_source']})."
        )
        fig = go.Figure()
        fig.add_trace(
            go.Bar(x=[f"{t:g}y" for t in carry["tenor_years"]], y=carry["carry_bp"], name="Carry")
        )
        fig.add_trace(
            go.Bar(
                x=[f"{t:g}y" for t in carry["tenor_years"]],
                y=carry["rolldown_bp"],
                name="Roll-down",
            )
        )
        charts.base_layout(
            fig, "Expected 3-month return if the curve is unchanged", "bp of price", "Tenor", 340
        )
        fig.update_layout(barmode="relative")
        ui.chart(fig, "carry")
        ui.chart(
            charts.bars(
                [f"{t:g}y" for t in carry["tenor_years"]],
                carry["breakeven_yield_rise_bp"],
                "Breakeven: yield rise that wipes out 3m carry + roll-down",
                "bp of yield",
                signed_colors=False,
                hover_fmt=".1f",
                height=260,
            ),
            "breakeven",
        )
        st.dataframe(
            carry.drop(columns=["curve_date", "funding_source"]).round(3),
            hide_index=True,
            width="stretch",
        )
        ui.note(
            "Duration approximation; assumes the curve does not move and overnight funding "
            "stays at today's rate for 3 months. Ranks where carry-per-unit-risk is "
            "highest; it is not a return forecast and ignores transaction costs and repo "
            "specialness."
        )

# ------------------------------------------------------------------------------ events
with tabs[7]:
    ev = A.derived(P, "mpc_events")
    cars = A.derived(P, "event_cars")
    avg = A.derived(P, "event_avg")
    if ev is None or ev.empty:
        st.info("No MPC decisions loaded. Run `uv run python scripts/ingest.py --snapshots`.")
    else:
        st.markdown("**MPC decisions** (parsed from RBI Governor's Statements)")
        st.dataframe(ev, hide_index=True, width="stretch")
        if cars is not None and "car_pct" in cars:
            piv = cars.pivot_table(index="index", columns="statement_date", values="car_pct")
            piv.columns = [f"{pd.Timestamp(c):%d-%b-%Y}" for c in piv.columns]
            ui.chart(
                charts.heatmap(
                    piv.round(3),
                    "Cumulative abnormal return, window [-1,+1] trading days (%)",
                    "CAR %",
                    "MPC statement",
                    "Index",
                    height=340,
                    fmt=".2f",
                    diverging=True,
                ),
                "cars",
            )
            st.dataframe(avg.round(3), hide_index=True, width="stretch")
        ui.note(
            "Constant-mean model, estimation window [-60,-11] trading days. Positive CAR = "
            "bond prices rose (yields fell). Announcement windows mix the decision with "
            "stance and guidance; with this few events the averages are descriptive and "
            "the cross-event t-statistic is shown only with at least 3 events of a type."
        )

# ------------------------------------------------------------------------------ credit
with tabs[8]:
    spreads = A.derived(P, "credit_spreads")
    buckets = A.derived(P, "credit_buckets")
    bharat = A.derived(P, "bharat_vs_gsec")
    if spreads is None or spreads.empty:
        st.info(
            "No credit quotes loaded yet. CD trades come from the F-TRAC market watch "
            "(populated during market hours); corporate bond / CP yields can be imported "
            "from an official file as data/raw/ccil/manual/inbox/corp_yields__<name>.csv "
            "(columns: date, isin, issuer, instrument, rating, maturity_date, ytm_pct)."
        )
    else:
        st.dataframe(spreads.round(3), hide_index=True, width="stretch")
        if buckets is not None and not buckets.empty:
            st.dataframe(buckets.round(1), hide_index=True, width="stretch")
    if bharat is not None and not bharat.empty:
        ui.chart(
            charts.lines(
                bharat,
                "AAA PSU (NSE BHARAT Bond) vs G-Sec index: cumulative total-return difference",
                "pp",
                height=300,
            ),
            "bharat",
        )
        ui.note(
            "Total-return comparison, not a yield spread: carry, credit-spread changes and "
            "the duration gap between the indices all contribute."
        )
