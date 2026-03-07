import csv
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import collector


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")

    def json(self):
        return self._payload


def test_validate_required_env_raises_when_missing(monkeypatch):
    for name in collector.REQUIRED_ENV_VARS:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(RuntimeError) as error:
        collector.validate_required_env()

    message = str(error.value)
    assert "MARKER" in message
    assert "GH_TOKEN" in message
    assert "GH_REPO" in message


def test_validate_required_env_returns_values(monkeypatch):
    monkeypatch.setenv("MARKER", "tp-token")
    monkeypatch.setenv("GH_TOKEN", "gh-token")
    monkeypatch.setenv("GH_REPO", "owner/repo")

    env = collector.validate_required_env()

    assert env["MARKER"] == "tp-token"
    assert env["GH_TOKEN"] == "gh-token"
    assert env["GH_REPO"] == "owner/repo"


def test_collect_flight_data_snapshot_name_and_schema(monkeypatch, tmp_path):
    calls = []
    payload = {
        "success": True,
        "data": [
            {"depart_date": "2026-01-05", "value": 180},
            {"depart_date": "2026-01-20", "value": 220},
        ],
    }

    def fake_get(url, params, timeout):
        calls.append((url, params, timeout))
        return FakeResponse(payload)

    monkeypatch.setattr(collector, "LOCAL_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(collector, "HOT_CITIES", ["NYC", "LHR"])
    monkeypatch.setattr(collector.requests, "get", fake_get)

    run_date = date(2026, 1, 1)
    csvfile = collector.collect_flight_data(
        api_token="test-token",
        days_ahead=10,
        run_date=run_date,
    )

    assert csvfile.name == "flight_prices_2026-01-01.csv"
    assert csvfile.exists()
    assert len(calls) == 2
    assert all(params["token"] == "test-token" for _, params, _ in calls)

    with csvfile.open(newline="", encoding="utf-8") as fp:
        rows = list(csv.reader(fp))

    assert rows[0] == ["origin", "destination", "search_date", "depart_date", "price"]

    data_rows = rows[1:]
    assert len(data_rows) == 2
    assert {(row[0], row[1]) for row in data_rows} == {("NYC", "LHR"), ("LHR", "NYC")}

    cutoff = run_date + collector.timedelta(days=10)
    for row in data_rows:
        assert len(row) == 5
        assert row[2] == "2026-01-01"
        depart = datetime.fromisoformat(row[3]).date()
        assert depart <= cutoff


def test_collect_skips_same_metro_pairs(monkeypatch, tmp_path):
    calls = []

    def fake_get(url, params, timeout):
        calls.append((url, params, timeout))
        return FakeResponse({"success": True, "data": []})

    monkeypatch.setattr(collector, "LOCAL_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(collector, "HOT_CITIES", ["TYO", "HND"])
    monkeypatch.setattr(collector.requests, "get", fake_get)

    csvfile = collector.collect_flight_data(
        api_token="test-token",
        days_ahead=10,
        run_date=date(2026, 1, 1),
    )

    assert csvfile.exists()
    assert len(calls) == 0

    with csvfile.open(newline="", encoding="utf-8") as fp:
        rows = list(csv.reader(fp))
    assert rows == [["origin", "destination", "search_date", "depart_date", "price"]]
