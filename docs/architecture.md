# Architecture

This repository implements a simple ingestion flow:

1. `collector.py` calls the Travelpayouts (Aviasales) latest prices API for configured route pairs.
2. The run produces a dated CSV snapshot: `flight_prices_YYYY-MM-DD.csv`.
3. The snapshot is written to local runtime storage: `runtime/snapshots/`.
4. Optional publishing (`PUSH_TO_GITHUB=true`, default `false`):
   - The snapshot is copied into a local clone of the data repository: `runtime/temp_flight_data/`.
   - If there is a change, the collector commits and pushes the file to the separate `flight-price-data` repository.
   - Authentication uses `GH_TOKEN` via a per-process git `http.extraheader` set through environment variables; the token is never placed in a URL, on the command line, or in `.git/config`.

   With publishing off, no git commands run and the log records `GitHub push disabled; snapshot saved locally`.

## Design Intent

- Keep ingestion logic in one repository (`travelpayouts-flight-collector`).
- Keep historical data snapshots in a separate repository (`flight-price-data`).
- Preserve a clean code repository while maintaining reproducible daily outputs.
