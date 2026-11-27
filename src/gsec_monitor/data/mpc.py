"""RBI Monetary Policy Committee decisions from RBI's own public pages.

* ``parse_statement_links``: the Monetary Policy Statements page
  (``Scripts/Annualpolicy.aspx``) lists "Governor's Statement: <date>" links for the current
  financial year.
* ``parse_decision``: each Governor's Statement states the decision in a standard sentence,
  e.g. "the MPC voted unanimously to increase the policy repo rate ... by 25 bps to 5.50 per
  cent" or "... to keep the policy repo rate ... unchanged at 5.25 per cent".

Only what the text states is extracted. A statement whose wording does not match raises
``ParseError`` instead of being guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from lxml import html as lxml_html

from gsec_monitor.errors import ParseError

_LINK = re.compile(r"Governor.s Statement:\s*([A-Z][a-z]+ \d{1,2}, \d{4})")
_DECISION = re.compile(
    r"MPC\s+(?:(?:voted|decided)\s+)?(?:unanimously\s+|by a majority[^,]{0,40},?\s+)?"
    r"(?:(?:voted|decided)\s+)?to\s+"
    r"(keep|increase|raise|reduce|cut|lower)\s+the policy repo rate"
    r"(?:\s+under the liquidity adjustment facility \(LAF\))?"
    r"(?:\s+unchanged)?(?:\s+by\s+(\d+)\s+(?:bps|basis points))?\s+(?:to|at)\s+(\d+\.\d+)\s+per cent",
    re.IGNORECASE,
)
_STANCE = re.compile(
    r"(?:change the stance to|continue with the|retain the|maintain the)\s+([a-z ]+?)"
    r"(?:\s+stance)?[.;]",
    re.IGNORECASE,
)
_DATE = re.compile(r"Date\s*:\s*([A-Z][a-z]{2} \d{1,2}, \d{4})")


@dataclass(frozen=True)
class MpcDecision:
    statement_date: date
    decision: str  # hike | cut | hold
    change_bp: int
    repo_after_pct: float
    stance: str | None


def _text(data: bytes) -> str:
    tree = lxml_html.fromstring(data.decode("utf-8", errors="replace"))
    for bad in tree.xpath("//script|//style"):
        bad.drop_tree()
    return " ".join(tree.text_content().split())


def parse_statement_links(data: bytes) -> list[tuple[date, str]]:
    """(statement date, absolute URL) for every Governor's Statement on the listing page."""
    tree = lxml_html.fromstring(data.decode("utf-8", errors="replace"))
    out = []
    for a in tree.xpath("//a[@href]"):
        m = _LINK.search(" ".join(a.text_content().split()))
        href = a.get("href", "")
        if m and "prid=" in href:
            d = datetime.strptime(m.group(1), "%B %d, %Y").date()
            url = href if href.startswith("http") else "https://www.rbi.org.in" + href
            out.append((d, url))
    return sorted(set(out))


def parse_decision(data: bytes) -> MpcDecision:
    txt = _text(data)
    dm = _DATE.search(txt)
    if not dm:
        raise ParseError("Governor's statement: release date not found")
    m = _DECISION.search(txt)
    if not m:
        raise ParseError("Governor's statement: policy repo rate decision sentence not found")
    verb, bps, level = m.group(1).lower(), m.group(2), float(m.group(3))
    if verb == "keep":
        decision, change = "hold", 0
    elif verb in {"increase", "raise"}:
        decision, change = "hike", int(bps) if bps else 0
    else:
        decision, change = "cut", -int(bps) if bps else 0
    if decision != "hold" and not bps:
        raise ParseError("rate changed but the size in bps was not stated")
    sm = _STANCE.search(txt[m.end():m.end() + 1500])
    return MpcDecision(
        statement_date=datetime.strptime(dm.group(1), "%b %d, %Y").date(),
        decision=decision,
        change_bp=change,
        repo_after_pct=level,
        stance=sm.group(1).strip().lower() if sm else None,
    )
