"""Event study of G-Sec index returns around RBI MPC decisions.

Method (constant-mean-return model, MacKinlay 1997):

* Daily log returns R_t of each NSE G-Sec index (trading days from the evidence-based
  calendar; the event day is the statement date, or the next trading day if it fell on a
  holiday).
* Estimation window [−60, −11] trading days: mean μ and standard deviation σ of R.
* Abnormal return AR_t = R_t − μ; cumulative abnormal return over the event window
  CAR = Σ AR_t, with standard error σ·√L (L = window length) and t = CAR / (σ√L).
* Average CAR across events of the same type (hike / cut / hold) with the cross-sectional
  standard error.

Interpretation: positive CAR on a bond index = prices rose = yields fell. Announcement-window
returns mix the decision with the stance, guidance and data released the same day, so the
result is an *association with the announcement*, not the causal effect of the rate change.
With four decisions in the public listing the averages are descriptive.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd

from gsec_monitor.errors import InsufficientDataError

#: minimum events of one type before a cross-event t-statistic is reported
MIN_EVENTS_FOR_T = 3


def event_car(
    returns: pd.Series,
    event_day: date,
    window: tuple[int, int] = (-1, 1),
    estimation: tuple[int, int] = (-60, -11),
) -> dict[str, float]:
    """CAR (%) and t-statistic for one event. ``returns`` is a date-indexed series in %."""
    r = returns.dropna().sort_index()
    idx = pd.DatetimeIndex(r.index)
    pos = int(idx.searchsorted(pd.Timestamp(event_day)))
    if pos >= len(r):
        raise InsufficientDataError(f"no trading day on/after {event_day}")
    lo_e, hi_e = pos + estimation[0], pos + estimation[1]
    lo_w, hi_w = pos + window[0], pos + window[1]
    if lo_e < 0 or hi_w >= len(r):
        raise InsufficientDataError(f"event {event_day}: estimation or event window outside data")
    est = r.iloc[lo_e : hi_e + 1]
    mu, sd = float(est.mean()), float(est.std(ddof=1))
    ar = r.iloc[lo_w : hi_w + 1] - mu
    L = len(ar)
    car = float(ar.sum())
    return {
        "event_day": idx[pos].date(),
        "car_pct": car,
        "t_stat": car / (sd * np.sqrt(L)),
        "est_mean_pct": mu,
        "est_sd_pct": sd,
        "window_days": L,
        "day0_return_pct": float(r.iloc[pos]),
    }


def event_study(
    levels: pd.DataFrame,
    events: pd.DataFrame,
    window: tuple[int, int] = (-1, 1),
    estimation: tuple[int, int] = (-60, -11),
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-event CARs for every index column, and averages by decision type.

    ``levels``: date-indexed index levels (one column per index).
    ``events``: columns ``statement_date``, ``decision``, ``change_bp``.
    """
    rets = np.log(levels / levels.shift(1)) * 100
    rows = []
    for ev in events.itertuples(index=False):
        for col in rets.columns:
            try:
                res = event_car(rets[col], ev.statement_date, window, estimation)
            except InsufficientDataError as exc:
                rows.append(
                    {
                        "statement_date": ev.statement_date,
                        "index": col,
                        "decision": ev.decision,
                        "status": str(exc),
                    }
                )
                continue
            rows.append(
                {
                    "statement_date": ev.statement_date,
                    "index": col,
                    "decision": ev.decision,
                    "change_bp": ev.change_bp,
                    **res,
                }
            )
    per_event = pd.DataFrame(rows)
    if per_event.empty or "car_pct" not in per_event:
        raise InsufficientDataError("no event had enough surrounding data")
    ok = per_event.dropna(subset=["car_pct"])
    avg = ok.groupby(["decision", "index"])["car_pct"].agg(["mean", "std", "count"]).reset_index()
    avg["se"] = avg["std"] / np.sqrt(avg["count"])
    # A cross-event t-statistic from one or two events is meaningless: withhold it.
    avg["t_stat"] = np.where(avg["count"] >= MIN_EVENTS_FOR_T, avg["mean"] / avg["se"], np.nan)
    return per_event, avg.rename(
        columns={"mean": "avg_car_pct", "std": "sd_car_pct", "count": "n_events"}
    )


def windows_table(
    levels: pd.DataFrame,
    events: pd.DataFrame,
    windows: Sequence[tuple[int, int]] = ((0, 0), (-1, 1), (0, 5)),
) -> pd.DataFrame:
    """CAR of each index for several event windows (robustness to window choice)."""
    frames = []
    for w in windows:
        per_event, _ = event_study(levels, events, window=w)
        frames.append(per_event.assign(window=f"[{w[0]},{w[1]}]"))
    return pd.concat(frames, ignore_index=True)
