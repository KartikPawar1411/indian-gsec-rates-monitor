"""Build the web slide deck and the one-pager / dashboard canvas from the committed outputs in reports/.

    python design/build_design.py        (from the repository root, after scripts/build_reports.py)

Standard library only. Every figure is read from reports/*.csv or from the generated research note;
nothing is typed in by hand.
"""
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "design"))

import corp_kit as K  # noqa: E402

REP = ROOT / "reports"
NOTE = (REP / "RESEARCH_NOTE.md").read_text(encoding="utf-8")


def rows(name):
    with open(REP / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def grab(pattern):
    m = re.search(pattern, NOTE, re.S)
    assert m, f"research note no longer matches: {pattern}"
    return m.groups()


def md_table(first_header):
    lines = NOTE[NOTE.index(f"| {first_header} |"):].splitlines()[2:]
    body = []
    for ln in lines:
        if not ln.startswith("|"):
            break
        body.append([c.strip() for c in ln.strip("|").split("|")])
    assert body, f"table '{first_header}' is empty"
    return body


mm = rows("money_market.csv")
shape = rows("shape.csv")
mvm = sorted(rows("market_vs_model.csv"), key=lambda r: float(r["maturity_years"]))
sh, prev = shape[-1], shape[-2]
mtoday = mm[-1]
asof = mtoday["observation_date"]
assert sh[""] == asof and mvm[0]["date"] == asof, "report files are from different dates"
durable = next(r for r in reversed(mm) if r["durable_liquidity_inr_cr"])
carry = md_table("Tenor")
indices = md_table("Index")
funding = grab(r"Funding ([\d.]+)% \(CCIL\.MM\.TREP\.WAVG")[0]
cushion_tenor, cushion_bp = grab(r"best cushion against a parallel sell-off is at (\w+)\s+\((\d+\.\d) bp")
mpc = grab(r"Decisions parsed from RBI Governor's Statements: (.*?)\.\n")[0].split("; ")
car = re.findall(r"\* (hike|hold): average CAR ([+-][\d.]+%) over (\d+) event\(s\)(?: \(t withheld: fewer than 3 events\)|, t = ([\d.]+))", NOTE)
assert len(car) == 2, "MPC event-study lines missing"
bill_lo, bill_hi = grab(r"T-Bills trade (\d+) to (\d+) bp above")
gsec_within = grab(r"sit within\s+([\d.]+) bp of the curve")[0]
sdl = grab(r"SDL spreads to the curve-implied G-Sec yield: (.*?)\.\n")[0]

# The note's carry table must agree with shape.csv where both report a par yield.
for tenor, col in (("2y", "par_2y_pct"), ("5y", "par_5y_pct"), ("10y", "par_10y_pct"), ("30y", "par_30y_pct")):
    row = next(r for r in carry if r[0] == tenor)
    assert abs(float(row[1]) - float(sh[col])) < 0.001, f"{tenor} par yield disagrees between note and shape.csv"

f2 = lambda x: f"{float(x):.2f}"  # noqa: E731
f3 = lambda x: f"{float(x):.3f}"  # noqa: E731
sbp = lambda x: f"{float(x):+.1f} bp"  # noqa: E731
DMY = lambda d: f"{int(d[8:10])} {'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[int(d[5:7]) - 1]} {d[:4]}"  # noqa: E731
FOOT = f"CCIL, RBI, NSE indices · data to {asof} · measured results, not forecasts"
dod = lambda col: f"{(float(sh[col]) - float(prev[col])) * 100:+.1f} bp"  # noqa: E731

carry_rows = [[r[0], r[1], r[2], r[3], r[4], r[5]] for r in carry]
cushion_idx = next(i for i, r in enumerate(carry) if r[0] == cushion_tenor)
mvm_rows = [[r["security"], r["instrument_class"], f"{float(r['maturity_years']):.1f}", f"{float(r['market_ytm_pct']):.3f}",
             f"{float(r['model_ytm_pct']):.3f}", f"{float(r['residual_bp']):+.1f}"] for r in mvm]
idx_rows = [[r[0].replace("Nifty ", ""), r[1], r[2], r[3], r[4], r[5]] for r in indices]
car_lines = [f"{k.capitalize()}: average CAR {v} over {n} event{'s' if int(n) > 1 else ''}" + (f", t = {t}" if t else " (t withheld: fewer than 3 events)") for k, v, n, t in car]

slides = [
    {"type": "cover", "id": "cover", "eyebrow": "Rates monitor · CCIL, RBI and NSE official data",
     "title": ["Indian G-Sec Rates Monitor", DMY(asof)],
     "lede": f"Repo {f2(mtoday['repo'])}%; 10-year par yield {f3(sh['par_10y_pct'])}%; 2s10s {float(sh['slope_2s10s_bp']):+.1f} bp; TREPS {float(mtoday['TREPS (CCIL)']):.4f}%",
     "tag": "Measured results from official data; not forecasts"},
    {"type": "kpi", "id": "money", "eyebrow": "Policy corridor and overnight money", "title": "Overnight rates cleared above repo",
     "cards": [("Policy repo", f"{f2(mtoday['repo'])}%", f"SDF {f2(mtoday['sdf'])}% · MSF {f2(mtoday['msf'])}%"),
               ("TREPS, CCIL", f"{float(mtoday['TREPS (CCIL)']):.4f}%", f"{sbp(mtoday['TREPS (CCIL) − repo (bp)'])} vs repo"),
               ("Call money, CCIL", f"{float(mtoday['Call (CCIL)']):.4f}%", f"{sbp(mtoday['Call (CCIL) − repo (bp)'])} vs repo"),
               ("Durable liquidity", f"₹{float(durable['durable_liquidity_inr_cr']):,.0f} cr", f"surplus, as of {DMY(durable['observation_date'])}")],
     "points": ["Overnight tightness alongside a durable surplus points to uneven distribution of liquidity across banks (single-day observation, not a regime call).",
                f"Repo basis for {DMY(asof)}: {mtoday['repo_basis']}."]},
    {"type": "kpi", "id": "curve", "eyebrow": "CCIL NSS par curve", "title": f"The curve slopes up: 2s10s {float(sh['slope_2s10s_bp']):+.1f} bp",
     "cards": [("2-year par", f"{f3(sh['par_2y_pct'])}%", f"day on day {dod('par_2y_pct')}"),
               ("5-year par", f"{f3(sh['par_5y_pct'])}%", f"day on day {dod('par_5y_pct')}"),
               ("10-year par", f"{f3(sh['par_10y_pct'])}%", f"day on day {dod('par_10y_pct')}"),
               ("30-year par", f"{f3(sh['par_30y_pct'])}%", f"day on day {dod('par_30y_pct')}")],
     "points": [f"Slopes: 2s10s {float(sh['slope_2s10s_bp']):+.1f} bp, 10s30s {float(sh['slope_10s30s_bp']):+.1f} bp; 2s5s10s fly {float(sh['fly_2s5s10s_bp']):+.1f} bp.",
                f"Forwards (continuously compounded): 1y1y {f3(sh['fwd_1y1y_pct'])}%, 5y5y {f3(sh['fwd_5y5y_pct'])}%."]},
    {"type": "table", "id": "carry", "eyebrow": f"Carry and roll-down · 3 months, unchanged curve, funded at {funding}%", "title": f"The widest breakeven cushion is at {cushion_tenor}: {cushion_bp} bp",
     "header": ["Tenor", "Par yield %", "Carry bp", "Roll-down bp", "Total bp", "Breakeven bp"], "widths": [12, 18, 16, 18, 16, 20], "hl": cushion_idx, "rows": carry_rows,
     "points": ["Breakeven: the parallel yield rise that wipes out the 3-month return. Assumes the curve does not move; not a forecast."]},
    {"type": "table", "id": "residuals", "eyebrow": "Market yields vs the CCIL curve", "title": f"T-Bills {bill_lo}–{bill_hi} bp above the curve; long G-Secs within {gsec_within} bp",
     "header": ["Security", "Class", "Years", "Market %", "Curve %", "Residual bp"], "widths": [24, 12, 12, 16, 16, 20], "rows": mvm_rows,
     "points": []},
    {"type": "table", "id": "indices", "eyebrow": "NSE G-Sec index performance · total return %", "title": "Longer duration has lagged over three months",
     "header": ["Index", "3M", "YTD", "1Y", "Vol 63d", "Max DD"], "widths": [40, 12, 12, 12, 12, 12], "rows": idx_rows,
     "points": [f"SDL spreads to the curve-implied G-Sec yield: {sdl}."]},
    {"type": "points", "id": "mpc", "eyebrow": "RBI MPC decisions and the 10-year benchmark", "title": "Announcement-window returns, four decisions",
     "points": ["Decisions: " + "; ".join(mpc) + "."] + car_lines
     + ["Clean-price index over [−1, +1] trading days (positive = yields fell); association with decision, stance and guidance together."]},
    {"type": "points", "id": "method", "dark": True, "eyebrow": "Method and caveats", "title": "Official data, CCIL's curve, no look-ahead",
     "points": ["Snapshot money-market and curve history is short; one day around tax dates or month-end can move overnight rates 20–40 bp.",
                "The NSS curve is CCIL's model; residuals mix relative value, liquidity, fitting weights and the maturity-year approximation.",
                "T-Bill residuals assume a simple ACT/365 money-market basis.",
                "Curve PCA is withheld until at least 60 daily changes are available.",
                "Raw data are not redistributed; the scripts re-download everything."]},
]
K.deck(ROOT / "design" / "slides", f"Indian G-Sec Rates Monitor - {DMY(asof)}", slides, FOOT,
       [("Money market", "cover"), ("Curve and carry", "curve"), ("Relative value and indices", "residuals"), ("Policy and method", "mpc")])

kp = [("Repo", f"{f2(mtoday['repo'])}%", "policy rate"), ("TREPS", f"{float(mtoday['TREPS (CCIL)']):.4f}%", f"{sbp(mtoday['TREPS (CCIL) − repo (bp)'])} vs repo"),
      ("10y par", f"{f3(sh['par_10y_pct'])}%", f"day on day {dod('par_10y_pct')}"), ("2s10s", f"{float(sh['slope_2s10s_bp']):+.1f} bp", "par curve slope"),
      ("5y5y fwd", f"{f3(sh['fwd_5y5y_pct'])}%", "continuously compounded")]
onepager = {"page_title": "G-Sec rates one-pager", "h": 1220, "board": "Rates one-pager", "eyebrow": "Rates monitor · CCIL, RBI, NSE",
            "title": f"10-year G-Sec {f3(sh['par_10y_pct'])}%, curve {float(sh['slope_2s10s_bp']):+.0f} bp steep",
            "subline": f"Data to {asof} · official sources · measured, not forecast",
            "rec_title": "Reading the data", "rec_lines": [("Curve:", "CCIL's NSS model, not a quote"), ("Carry:", "unchanged-curve arithmetic")],
            "kpis": kp,
            "left": [{"title": "Carry and roll-down, 3 months, bp", "table": (["Tenor", "Par %", "Total", "Breakeven"], [[r[0], r[1], r[4], r[5]] for r in carry_rows])}],
            "right": [{"title": "Index total return, 1 year %", "bars": [(r[0], float(r[3]), f"{float(r[3]):+.2f}%") for r in idx_rows]}],
            "risks_title": "Overnight spreads to repo",
            "risks": [(lab, sbp(mtoday[f"{lab} − repo (bp)"]), f"{float(mtoday[lab]):.4f}%") for lab in ("Call (CCIL)", "TREPS (CCIL)", "Basket repo (CCIL)", "Special repo (CCIL)")],
            "boxes": [("Sources", "CCIL NSS curve, tenor yields and money market; RBI policy rates and MMO; NSE G-Sec indices"),
                      ("Caveats", "Short snapshot history; residuals mix relative value with model and maturity-year error")],
            "foot": FOOT}
dash = {"page_title": "G-Sec rates dashboard concept", "h": 1400, "board": "Rates dashboard concept", "brand": "Indian G-Sec Rates Monitor", "tag": "Official data",
        "toggles": ["Curve", "Money market", "Indices"], "toggle_label": "View",
        "nav": ["Overview", "Policy corridor", "Money market", "Par curve", "Forwards", "Market vs curve", "Carry and roll", "Indices", "MPC events", "Data health"],
        "side_note": ("Coverage", f"{len(shape)} curve dates", f"NSE G-Sec indices: {rows('gsec_stats.csv')[0]['n_obs']} sessions"),
        "title": "Overview", "subline": f"Policy rates, overnight money, the CCIL curve and G-Sec indices · data to {asof}",
        "alert": ("Curve history is short.", "Snapshot feeds accumulate per run; PCA waits for 60 daily changes."),
        "kpis": [("Repo", f"{f2(mtoday['repo'])}%", "policy"), ("TREPS", f"{float(mtoday['TREPS (CCIL)']):.4f}%", sbp(mtoday["TREPS (CCIL) − repo (bp)"])),
                 ("2y par", f"{f3(sh['par_2y_pct'])}%", dod("par_2y_pct")), ("10y par", f"{f3(sh['par_10y_pct'])}%", dod("par_10y_pct")),
                 ("30y par", f"{f3(sh['par_30y_pct'])}%", dod("par_30y_pct")), ("2s10s", f"{float(sh['slope_2s10s_bp']):+.1f} bp", "slope")],
        "chart": {"title": "3-month carry and roll-down by tenor", "sub": f"bp · unchanged curve, funded at TREPS {funding}%",
                  "labels": [r[0] for r in carry], "ticks": [carry[0][0], carry[len(carry) // 2][0], carry[-1][0]],
                  "series": [("Carry", [float(r[2]) for r in carry], K.NAVY), ("Roll-down", [float(r[3]) for r in carry], K.BLUE)]},
        "rows": [[{"title": "Market vs curve", "table": (["Security", "Years", "Residual bp"], [[r[0], r[2], r[5]] for r in mvm_rows])},
                  {"title": "Index total return, 1 year %", "bars": [(r[0], float(r[3]), f"{float(r[3]):+.2f}%") for r in idx_rows]}]],
        "foot": FOOT}
K.canvas(ROOT / "design" / "canvas", "Indian G-Sec Rates Monitor - One-Pager and Dashboard Design", onepager, dash)
print("built")
