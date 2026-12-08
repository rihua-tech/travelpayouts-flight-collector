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


ALL_ENV_VARS = ("MARKER", "GH_TOKEN", "GH_REPO", "PUSH_TO_GITHUB")


@pytest.fixture
def clean_env(monkeypatch):
    for name in ALL_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.mark.parametrize("value", [None, "", "false", "0", "no", "off", "False"])
def test_push_disabled_by_default_and_for_falsy_values(clean_env, value):
    if value is not None:
        clean_env.setenv("PUSH_TO_GITHUB", value)
    assert collector.push_enabled() is False


@pytest.mark.parametrize("value", ["true", "TRUE", "1", "yes", "on", " true "])
def test_push_enabled_for_truthy_values(clean_env, value):
    clean_env.setenv("PUSH_TO_GITHUB", value)
    assert collector.push_enabled() is True


def test_validate_required_env_push_off_only_needs_marker(clean_env):
    with pytest.raises(RuntimeError) as error:
        collector.validate_required_env()
    message = str(error.value)
    assert "MARKER" in message
    assert "GH_TOKEN" not in message
    assert "GH_REPO" not in message

    clean_env.setenv("MARKER", "tp-token")
    env = collector.validate_required_env()
    assert env == {"MARKER": "tp-token"}


def test_validate_required_env_push_on_requires_github_vars(clean_env):
    clean_env.setenv("PUSH_TO_GITHUB", "true")
    clean_env.setenv("MARKER", "tp-token")

    with pytest.raises(RuntimeError) as error:
        collector.validate_required_env()
    message = str(error.value)
    assert "GH_TOKEN" in message
    assert "GH_REPO" in message


def test_validate_required_env_returns_values(clean_env):
    clean_env.setenv("MARKER", "tp-token")
    clean_env.setenv("GH_TOKEN", "gh-token")
    clean_env.setenv("GH_REPO", "owner/repo")

    env = collector.validate_required_env(push=True)

    assert env["MARKER"] == "tp-token"
    assert env["GH_TOKEN"] == "gh-token"
    assert env["GH_REPO"] == "owner/repo"


def test_main_push_disabled_saves_locally_and_skips_git(clean_env, tmp_path, capsys):
    clean_env.setenv("MARKER", "tp-token")
    snapshot = tmp_path / "flight_prices_2026-01-01.csv"

    def fake_collect(api_token):
        snapshot.write_text("origin,destination,search_date,depart_date,price\n")
        return snapshot

    def fail(*args, **kwargs):
        raise AssertionError("git must not run when push is disabled")

    clean_env.setattr(collector, "collect_flight_data", fake_collect)
    clean_env.setattr(collector, "push_to_github", fail)
    clean_env.setattr(collector, "run", fail)

    collector.main()

    out = capsys.readouterr().out
    assert snapshot.exists()
    assert "GitHub push disabled; snapshot saved locally" in out
    assert "Collection job finished successfully" in out


def test_main_push_enabled_calls_push(clean_env, tmp_path):
    clean_env.setenv("PUSH_TO_GITHUB", "true")
    clean_env.setenv("MARKER", "tp-token")
    clean_env.setenv("GH_TOKEN", "gh-token-value")
    clean_env.setenv("GH_REPO", "owner/repo")
    snapshot = tmp_path / "flight_prices_2026-01-01.csv"
    pushed = []

    clean_env.setattr(collector, "collect_flight_data", lambda api_token: snapshot)
    clean_env.setattr(
        collector,
        "push_to_github",
        lambda csvfile, gh_token, gh_repo: pushed.append((csvfile, gh_token, gh_repo)),
    )

    collector.main()

    assert pushed == [(snapshot, "gh-token-value", "owner/repo")]


def test_main_failure_output_is_redacted(clean_env, capsys):
    secret = "ghp_" + "A" * 36
    clean_env.setenv("MARKER", "tp-token")

    def boom(api_token):
        raise RuntimeError(f"failed with https://x-access-token:{secret}@github.com/o/r.git")

    clean_env.setattr(collector, "collect_flight_data", boom)

    with pytest.raises(SystemExit) as exit_info:
        collector.main()

    assert exit_info.value.code == 1
    captured = capsys.readouterr()
    assert secret not in captured.out
    assert secret not in captured.err
    assert "Collection job failed" in captured.out


def test_push_to_github_keeps_token_out_of_commands(clean_env, tmp_path):
    token = "github_pat_" + "B" * 40
    clean_env.setenv("GH_TOKEN", token)
    clone_dir = tmp_path / "clone"
    (clone_dir / ".git").mkdir(parents=True)
    csvfile = tmp_path / "flight_prices_2026-01-01.csv"
    csvfile.write_text("header\n")
    calls = []

    class Result:
        stdout = " M flight_prices_2026-01-01.csv"

    def fake_run(cmd, env=None):
        calls.append((cmd, env))
        return Result()

    clean_env.setattr(collector, "CLONE_DIR", clone_dir)
    clean_env.setattr(collector, "run", fake_run)

    collector.push_to_github(csvfile, gh_token=token, gh_repo="owner/repo")

    for cmd, _ in calls:
        joined = " ".join(map(str, cmd))
        assert token not in joined
        assert "x-access-token" not in joined
        assert "@github.com" not in joined

    network_calls = [(cmd, env) for cmd, env in calls if cmd[3] in ("pull", "push")]
    assert [cmd[3] for cmd, _ in network_calls] == ["pull", "push"]
    for _, env in network_calls:
        assert env is not None
        assert env["GIT_TERMINAL_PROMPT"] == "0"
        index = int(env["GIT_CONFIG_COUNT"]) - 1
        assert env[f"GIT_CONFIG_KEY_{index}"] == "http.https://github.com/.extraheader"
        assert env[f"GIT_CONFIG_VALUE_{index}"].startswith("Authorization: Basic ")

    set_url = next(cmd for cmd, _ in calls if cmd[3:5] == ["remote", "set-url"])
    assert set_url[-1] == "https://github.com/owner/repo.git"
    assert (clone_dir / csvfile.name).exists()


def test_git_auth_env_appends_to_existing_git_config_count(clean_env):
    clean_env.setenv("GIT_CONFIG_COUNT", "1")
    clean_env.setenv("GIT_CONFIG_KEY_0", "core.autocrlf")
    clean_env.setenv("GIT_CONFIG_VALUE_0", "false")

    env = collector.git_auth_env("some-token-value")

    assert env["GIT_CONFIG_COUNT"] == "2"
    assert env["GIT_CONFIG_KEY_0"] == "core.autocrlf"
    assert env["GIT_CONFIG_KEY_1"] == "http.https://github.com/.extraheader"


def test_redact_secrets_masks_known_patterns(clean_env):
    gh_token = "github_pat_" + "C" * 40
    clean_env.setenv("GH_TOKEN", gh_token)
    clean_env.setenv("MARKER", "travelpayouts-marker-value")
    basic = collector._basic_auth_value(gh_token)

    text = (
        f"url=https://x-access-token:{gh_token}@github.com/o/r.git "
        f"header=Authorization: Basic {basic} "
        f"query=?token=travelpayouts-marker-value&x=1 "
        f"classic=ghp_{'D' * 36} bare={gh_token}"
    )
    redacted = collector.redact_secrets(text)

    assert gh_token not in redacted
    assert basic not in redacted
    assert "travelpayouts-marker-value" not in redacted
    assert "ghp_" + "D" * 36 not in redacted
    assert collector.redact_secrets("") == ""
    assert collector.redact_secrets(None) is None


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
