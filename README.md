# travelpayouts-flight-collector

Portfolio support project for real API ingestion.

This repository runs a daily Python collector that pulls flight price data from the Travelpayouts (Aviasales) API and publishes dated CSV snapshots to a separate data repository.

## Project Purpose

- Ingest live flight pricing data from a public travel API.
- Produce immutable, date-stamped CSV snapshots.
- Keep ingestion code separate from historical data storage.

## What Data Is Collected

For each configured origin/destination city pair, the collector requests latest prices and writes rows with:

- `origin`
- `destination`
- `search_date`
- `depart_date`
- `price`

API endpoint used:

- `https://api.travelpayouts.com/aviasales/v3/get_latest_prices`

## Repository Boundary

- `travelpayouts-flight-collector` (this repo):
  - ingestion code
  - runtime job execution
  - local temporary runtime artifacts (ignored)
- `flight-price-data` (separate repo):
  - committed daily CSV snapshots only

This separation is intentional for portfolio clarity: code lifecycle and data lifecycle are managed independently.

## Local Run

1. Install dependencies:
   - `pip install -r requirements.txt`
2. Create `.env` from `.env.example` and set real values.
3. Run collector:
   - `python collector.py`

## Required Environment Variables

- `MARKER`: Travelpayouts API token
- `GH_TOKEN`: GitHub token with push access to target data repo
- `GH_REPO`: target data repo in `owner/repo` format (example: `rihua-tech/flight-price-data`)

## Scheduling Overview

- For Windows Task Scheduler, use `scripts/run_daily.bat` to execute `collector.py` on a daily schedule.
- The script can also be scheduled using any cron-compatible scheduler.

## Output Naming Convention

- Snapshot filename: `flight_prices_YYYY-MM-DD.csv`
- Local runtime path (ignored): `runtime/snapshots/`
- Data repo publish target: `flight-price-data` repository

## Limitations and Notes

- Depends on Travelpayouts API availability and response quality.
- API/network failures can reduce rows for a run.
- Current implementation is intentionally lightweight and focused on ingestion + snapshot publishing.
