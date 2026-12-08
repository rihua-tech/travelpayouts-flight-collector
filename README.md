# travelpayouts-flight-collector

Python-based daily API ingestion job that collects live flight prices from Travelpayouts (Aviasales), saves dated CSV snapshots locally, and can optionally publish them to a separate data repository.

## Purpose

- Ingest flight price data from a real external API.
- Produce immutable daily CSV snapshots.
- Keep ingestion code and historical data storage in separate repositories.

## Data Source

- API: `https://api.travelpayouts.com/aviasales/v3/get_latest_prices`
- Scope: configured origin/destination city pairs in `collector.py`
- Output cadence: one snapshot per run (typically daily)

## Repository Boundary

- `travelpayouts-flight-collector` (this repo): ingestion code, tests, CI, scheduling script
- [`flight-price-data`](https://github.com/rihua-tech/flight-price-data) (companion repo): historical CSV snapshots only

This boundary keeps the collector repository clean and portfolio-focused.

## Runtime Flow

- See [docs/architecture.md](docs/architecture.md) for the pipeline flow.
- See [docs/output-schema.md](docs/output-schema.md) for output fields and naming.

## Local Setup

1. Install dependencies:
   - `pip install -r requirements.txt`
2. Create `.env` from `.env.example`.
3. Set environment variables:
   - `MARKER` (required)
   - `PUSH_TO_GITHUB` (optional, default `false`; when `false`, snapshots stay local and no git commands run)
   - `GH_TOKEN`, `GH_REPO` (required only when `PUSH_TO_GITHUB=true`)

## Run

- Manual run: `python collector.py`
- Scheduled run (Windows): `scripts/run_daily.bat`

## Output Naming Convention

- Snapshot file pattern: `flight_prices_YYYY-MM-DD.csv`
- Published snapshot history repo: [`flight-price-data`](https://github.com/rihua-tech/flight-price-data)

## Quality Checks

- Lint: `ruff check collector.py tests`
- Tests: `pytest -q`
- CI: GitHub Actions workflow in `.github/workflows/ci.yml`

## Limitations

- API availability and returned data quality depend on Travelpayouts.
- Some routes may return no data or be rejected by API validation.
- This project is intentionally lightweight: ingestion + snapshot publishing.
