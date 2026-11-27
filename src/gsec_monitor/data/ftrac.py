"""F-TRAC (CCIL) certificate-of-deposit secondary market watch, and manual corporate yields.

The public page ``CD_SEC_MEM_MARK_WATC_VIEW.aspx`` shows the day's reported CD trades
(ISIN, issuer description, maturity, residual days, trades, value, last / weighted-average
price and yield). Outside market hours the grid holds placeholder rows ("-"), which parse to
an empty frame rather than being treated as data.

Corporate bond (NCD) and commercial-paper yields have no equivalent public GET page; they are
imported manually from an official file with the columns documented in
``CORP_YIELD_COLUMNS`` (see docs/DATA_SOURCES.md).
"""

from __future__ import annotations

import re
from datetime import date, datetime

import numpy as np
import pandas as pd
from lxml import html as lxml_html

from gsec_monitor.errors import ParseError, SchemaChangedError

CD_HEADER = ["ISIN", "Description", "Maturity Date", "Resi Days", "Sett Type", "Trades",
             "TTA (Rs.in Crs)", "LTP", "LTY", "Open", "High", "Low", "WAP", "WAY"]
CORP_YIELD_COLUMNS = {"date", "isin", "issuer", "instrument", "rating", "maturity_date",
                      "ytm_pct"}
_DATE = re.compile(r"(\d{2}-[A-Za-z]{3}-\d{4})")


def _num(x: str) -> float:
    x = x.replace(",", "").strip()
    try:
        return float(x)
    except ValueError:
        return float("nan")


def parse_cd_market_watch(data: bytes, page_date: date | None = None) -> pd.DataFrame:
    """Parse the CD market-watch grid. Returns one row per ISIN with trades (may be empty)."""
    tree = lxml_html.fromstring(data.decode("utf-8", errors="replace"))
    grids = tree.xpath("//table[contains(@id, 'SecondaryMarketWatch')]")
    if not grids:
        raise SchemaChangedError("ftrac_cd", {"grvCDSecondaryMarketWatch"}, set())
    rows = [[" ".join(c.text_content().split()) for c in tr.xpath("./th|./td")]
            for tr in grids[0].xpath(".//tr")]
    header = next((r for r in rows if r[:3] == CD_HEADER[:3]), None)
    if header is None or header[: len(CD_HEADER)] != CD_HEADER:
        raise SchemaChangedError("ftrac_cd", set(CD_HEADER), set(header or []))
    if page_date is None:
        m = _DATE.search(" ".join(tree.text_content().split()))
        if not m:
            raise ParseError("F-TRAC page date not found")
        page_date = datetime.strptime(m.group(1), "%d-%b-%Y").date()
    recs = []
    for r in rows:
        if len(r) < len(CD_HEADER) or not r[0].startswith("INE"):
            continue  # header, totals and '-' placeholder rows
        d = dict(zip(CD_HEADER, r, strict=False))
        try:
            mat = datetime.strptime(d["Maturity Date"], "%d-%b-%Y").date()
        except ValueError:
            mat = pd.to_datetime(d["Maturity Date"], dayfirst=True).date()
        recs.append({
            "date": page_date, "isin": d["ISIN"], "issuer": d["Description"],
            "instrument": "CD", "rating": None, "maturity_date": mat,
            "residual_days": _num(d["Resi Days"]), "trades": _num(d["Trades"]),
            "value_inr_cr": _num(d["TTA (Rs.in Crs)"]), "ytm_pct": _num(d["WAY"]),
            "yield_basis": "money-market (F-TRAC weighted-average yield)",
        })
    out = pd.DataFrame(recs)
    if not out.empty:
        out = out[np.isfinite(out["ytm_pct"]) & (out["trades"] > 0)]
    return out


def normalize_corp_yields(df: pd.DataFrame) -> pd.DataFrame:
    """Manual corporate yield file → canonical columns (see CORP_YIELD_COLUMNS)."""
    cols = {c.strip().lower(): c for c in df.columns}
    if not CORP_YIELD_COLUMNS <= set(cols):
        raise SchemaChangedError("corp_yields", CORP_YIELD_COLUMNS, set(cols))
    out = pd.DataFrame({k: df[cols[k]] for k in CORP_YIELD_COLUMNS})
    out["date"] = pd.to_datetime(out["date"]).dt.date
    out["maturity_date"] = pd.to_datetime(out["maturity_date"]).dt.date
    out["ytm_pct"] = pd.to_numeric(out["ytm_pct"], errors="coerce")
    out["residual_days"] = [(m - d).days for d, m in zip(out["date"], out["maturity_date"],
                                                        strict=True)]
    out["yield_basis"] = np.where(out["instrument"].str.upper().isin(["CP", "CD"]),
                                  "money-market", "bond YTM (semi-annual or annual per file)")
    return out
