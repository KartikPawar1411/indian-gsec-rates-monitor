"""Rebuild derived datasets, then export charts, tables and the research note to reports/.

uv run python scripts/build_reports.py              # pipeline + reports
uv run python scripts/build_reports.py --no-reports # pipeline only
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from gsec_monitor import pipeline
from gsec_monitor.config import load_settings
from gsec_monitor.logging import configure_logging, get_logger
from gsec_monitor.storage import MarketStore, assert_real_market_store


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-reports", action="store_true")

    args = ap.parse_args(argv)
    settings = load_settings()
    configure_logging(settings.runtime.log_level, settings.runtime.log_format)
    log = get_logger("scripts.build_reports")
    with MarketStore(settings.db_path) as store:
        assert_real_market_store(store)
        result = pipeline.build(store, settings)
        if not args.no_reports:
            import report_outputs

            report_outputs.write_all(settings, store, result)
    log.info("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
