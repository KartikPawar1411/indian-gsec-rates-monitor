# Indian G-Sec Rates Monitor

RBI policy corridor, INR overnight money market and the CCIL G-Sec curve, built only on official public data.

![preview](reports/charts/curve.png)

## Features
* Policy corridor (repo/SDF/MSF) vs CCIL call/TREPS/repo and RBI MMO; spreads to repo (bp), corridor position, net LAF liquidity
* CCIL Nelson-Siegel-Svensson zero, par and 3-month forward curves; 2s10s, 10s30s, 2s5s10s fly, 1y1y, 5y5y; day changes; par-bond DV01
* Compounding convention tested empirically against CCIL's benchmark bonds (continuous: 5.8 bp RMSE vs 12.5 / 24.6 bp)
* Market-vs-curve residuals for T-Bills, G-Secs and SDL spreads, with maturity-uncertainty bands
* Curve PCA of daily changes (activates once ≥ 60 changes are stored)
* NSE G-Sec index performance by maturity bucket
* **Exports a documented risk-free zero curve** (`data/processed/exports/risk_free_curve.parquet`) for downstream projects
* RBI MPC event study on G-Sec indices (decisions parsed from RBI Governor's Statements)
* Carry and roll-down by tenor (exact repricing on the unchanged curve, TREPS funding)
* Credit spreads: F-TRAC CD trades and imported NCD/CP yields vs the CCIL curve; AAA PSU (BHARAT Bond) vs G-Sec index

Measured results, regenerated on every build: [docs/RESEARCH_NOTE.md](docs/RESEARCH_NOTE.md).

## Data sources

| Dataset | What | Access |
|---|---|---|
| `nse_index_close` | NSE `ind_close_all` (G-Sec indices) | automated, daily archive |
| `ccil_zcyc` | CCIL NSS zero-curve parameters | automated (latest 2 dates); history via CCIL Excel export → manual |
| `ccil_tenor_yields` | CCIL tenor-wise indicative yields | automated (latest date); manual for history |
| `ccil_money_market` | CCIL call / TREP / repo summary | automated (latest 2 dates); manual for history |
| `rbi_policy_rates` | RBI homepage 'Current Rates' | automated (rate in force on retrieval date) |
| `rbi_mmo` | RBI Money Market Operations release | automated via RSS (~10 recent); manual for older |
| `fbil_*` | FBIL T-Bill / MIBOR / OIS benchmarks | manual only (registration + reCAPTCHA) |

Automated fetching is limited to public files and pages that need no login, captcha or
client-side decryption, throttled to one request per second per host. Everything else goes
through manual import (below). Raw and processed data are **not** in this repository. Source
terms restrict redistribution (CCIL: no commercial use without written permission). The
scripts re-download everything. See [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

## Install

Requires Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                      # creates .venv from uv.lock
```

## Run

```bash
uv run python scripts/ingest.py --all          # download official data (history window in config/settings.toml)
uv run python scripts/build_reports.py         # derived datasets, charts, research note
uv run streamlit run app.py                    # dashboard
```

Useful variants:

```bash
uv run python scripts/ingest.py --snapshots                     # only the current official pages
uv run python scripts/ingest.py --nse nse_index_close --start 2026-11-01
uv run python scripts/ingest.py --import-dir <folder> --nse nse_index_close   # official NSE files you already have
uv run python scripts/ingest.py --manual                        # files in data/raw/<source>/manual/inbox/
```

Manual import: save the official file as `data/raw/<source>/manual/inbox/<dataset>__<name>.<ext>`
(for example `ccil_zcyc__2026.xlsx`, `fbil_tbill__oct.csv`, `rbi_mmo__2026-11-26.html`)
and run `--manual`. Files are copied into the immutable raw store; re-running is a no-op.

## Quality gates

```bash
uv run pytest            # unit + integration tests on synthetic fixtures (no network)
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

## Configuration

`config/settings.toml` (sources, history windows, thresholds). Environment variables override
runtime keys: see `.env.example` (`GSEC_DATA_DIR`, `GSEC_LOG_LEVEL`, `GSEC_LOG_FORMAT`,
`GSEC_HTTP_TIMEOUT_S`, `GSEC_HTTP_MIN_INTERVAL_S`, `GSEC_HTTP_MAX_RETRIES`, `GSEC_REPO_ROOT`).

## Repository layout

```
src/gsec_monitor/   config · logging · calendars · storage · validation · data (sources, loaders, ingest) ·
                analytics · visualization · pipeline
app.py          Streamlit dashboard (layout only)
scripts/        ingest.py · build_reports.py · report_outputs.py
tests/          unit · integration · fixtures (synthetic, generated in memory)
docs/           METHODOLOGY · DATA_DICTIONARY · DATA_SOURCES · ARCHITECTURE · RESEARCH_NOTE · INTERVIEW_GUIDE
reports/        generated charts, CSV tables, research note
design/         presentation layer: web deck, one-pager and dashboard concept (build_design.py)
data/           raw/ processed/ reference/   (contents git-ignored)

```

## Presentation design

`design/` adds a presentation layer in the same navy and blue palette as the dashboard.
`python design/build_design.py` regenerates it from the committed `reports/` outputs (money market, curve shape, market vs curve, index statistics and the research note); it fetches nothing and changes no data, and it checks that the note's par yields agree with `shape.csv`.

- `design/slides/project/`: an 8-slide web deck (one HTML file per slide plus a shared `deck.css`)
- `design/canvas/project/`: a one-pager (`Main.dc.html`) and a dashboard concept (`Dashboard.dc.html`)

Every figure is a measured result from official data to 2026-11-27; carry and roll-down assume an unchanged curve and are not forecasts.

| One-pager | Deck |
|---|---|
| ![One-pager](design/preview/one_pager.png) | ![Deck slides](design/preview/deck_slides_1.png) |

## Limitations

End-of-day official data only (no intraday, no bid/ask). Snapshot sources give short histories
until daily runs accumulate or manual exports are imported. Not investment advice; model
residuals are not trade recommendations.

## Data use

Non-commercial research. Data © the respective publishers (NSE, CCIL, RBI, NSDL, FBIL).
