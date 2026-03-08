# Output Schema

Each snapshot file contains one header row and many route-level price rows.

## Columns

- `origin`: origin city/airport code used in API request
- `destination`: destination city/airport code used in API request
- `search_date`: date when the collector run was executed (`YYYY-MM-DD`)
- `depart_date`: departure date returned by API (`YYYY-MM-DD`)
- `price`: flight price value returned by API

## Snapshot Naming

- Pattern: `flight_prices_YYYY-MM-DD.csv`
- Example: `flight_prices_2026-03-07.csv`

## Snapshot Location

- Local runtime output: `runtime/snapshots/`
- Published historical storage: separate `flight-price-data` repository
