#!/usr/bin/env python3
import base64
import csv
import os
import re
import shutil
import subprocess
import sys
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv

# Always anchor paths to this script's folder
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")   # <-- IMPORTANT

RUNTIME_DIR = BASE_DIR / "runtime"
LOCAL_OUTPUT_DIR = RUNTIME_DIR / "snapshots"
CLONE_DIR  = RUNTIME_DIR / "temp_flight_data"
CURRENCY   = "usd"
MARKET     = "us"
DAYS_AHEAD = 150

HOT_CITIES = ["NYC","LHR","DXB","TYO","SIN","CDG","LAX","HND","SYD","MIA"]
REQUIRED_ENV_VARS = ("MARKER",)
# Only required when PUSH_TO_GITHUB is enabled.
PUSH_REQUIRED_ENV_VARS = ("GH_TOKEN", "GH_REPO")
TRUTHY_VALUES = {"1", "true", "yes", "on"}
SECRET_ENV_VARS = ("MARKER", "GH_TOKEN")
# Normalize airport/city aliases to avoid invalid same-metro route pairs.
METRO_EQUIVALENTS = {
    "HND": "TYO",
    "NRT": "TYO",
    "JFK": "NYC",
    "LGA": "NYC",
    "EWR": "NYC",
}

def log(level: str, message: str):
    ts = datetime.now().isoformat(timespec="seconds")
    print(f"{ts} [{level}] {message}")

def redact_secrets(text):
    if not text:
        return text

    redacted = str(text)
    # Mask any configured secret value wherever it appears (incl. its basic-auth form).
    for name in SECRET_ENV_VARS:
        value = os.getenv(name)
        if value and len(value) >= 6:
            redacted = redacted.replace(value, "***")
            redacted = redacted.replace(_basic_auth_value(value), "***")
    redacted = re.sub(r"(x-access-token:)[^@\s]+@", r"\1***@", redacted)
    redacted = re.sub(r"([?&]token=)[^&\s]+", r"\1***", redacted)
    redacted = re.sub(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})", "***", redacted)
    redacted = re.sub(r"(?i)(authorization:\s*(?:basic|bearer)\s+)\S+", r"\1***", redacted)
    return redacted

def normalize_code(code):
    return METRO_EQUIVALENTS.get(code, code)

def push_enabled():
    """GitHub publishing is opt-in: PUSH_TO_GITHUB=true (default false)."""
    return (os.getenv("PUSH_TO_GITHUB") or "").strip().lower() in TRUTHY_VALUES

def validate_required_env(push=None):
    if push is None:
        push = push_enabled()
    names = REQUIRED_ENV_VARS + (PUSH_REQUIRED_ENV_VARS if push else ())
    values = {name: os.getenv(name) for name in names}
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise RuntimeError(
            f"Missing env vars: {missing}. "
            "Set values in .env or environment variables."
        )
    return values

def collect_flight_data(api_token=None, days_ahead=DAYS_AHEAD, run_date=None):
    token = api_token or os.getenv("MARKER")
    if not token:
        raise RuntimeError("Missing MARKER token for API collection.")

    today       = run_date or date.today()
    search_date = today.isoformat()
    cutoff      = today + timedelta(days=days_ahead)
    stats = {
        "routes_total": 0,
        "routes_with_data": 0,
        "rows_written": 0,
        "empty_routes": 0,
        "routes_skipped": 0,
        "invalid_routes": 0,
        "route_errors": 0,
        "item_errors": 0,
    }

    LOCAL_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csvname = LOCAL_OUTPUT_DIR / f"flight_prices_{search_date}.csv"

    with open(csvname, "w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow(["origin","destination","search_date","depart_date","price"])

        for origin in HOT_CITIES:
            for dest in HOT_CITIES:
                if origin == dest:
                    continue
                if normalize_code(origin) == normalize_code(dest):
                    stats["routes_skipped"] += 1
                    log("INFO", f"{origin}->{dest}: skipped (same metro area)")
                    continue

                stats["routes_total"] += 1
                route = f"{origin}->{dest}"
                endpoint = "https://api.travelpayouts.com/aviasales/v3/get_latest_prices"
                params = {
                    "origin": origin,
                    "destination": dest,
                    "currency": CURRENCY,
                    "market": MARKET,
                    "period_type": "year",
                    "token": token,
                }

                try:
                    response = requests.get(endpoint, params=params, timeout=10)
                    response.raise_for_status()
                    payload = response.json()

                    if payload.get("success") and payload.get("data"):
                        route_rows = 0
                        for item in payload["data"]:
                            try:
                                dep = datetime.fromisoformat(item["depart_date"]).date()
                                if dep <= cutoff:
                                    w.writerow([origin, dest, search_date, dep.isoformat(), item["value"]])
                                    route_rows += 1
                            except Exception as item_error:  # noqa: BLE001 - skip bad item, keep run going
                                stats["item_errors"] += 1
                                log("WARN", f"{route}: skipping malformed item ({item_error})")

                        if route_rows > 0:
                            stats["routes_with_data"] += 1
                            stats["rows_written"] += route_rows
                            log("INFO", f"{route}: wrote {route_rows} rows")
                        else:
                            stats["empty_routes"] += 1
                            log("INFO", f"{route}: no rows within {days_ahead}-day window")
                    else:
                        stats["empty_routes"] += 1
                        log("WARN", f"{route}: API returned no data")
                except requests.HTTPError as e:
                    status_code = e.response.status_code if e.response is not None else "unknown"
                    if status_code == 400:
                        stats["invalid_routes"] += 1
                        log("WARN", f"{route}: API rejected route (HTTP 400), skipping")
                        continue
                    stats["route_errors"] += 1
                    log("ERROR", f"{route}: HTTP error ({status_code})")
                except requests.RequestException as e:
                    stats["route_errors"] += 1
                    log("ERROR", f"{route}: request failure ({redact_secrets(str(e))})")
                except Exception as e:  # noqa: BLE001 - one bad route must not abort the run
                    stats["route_errors"] += 1
                    log("ERROR", f"{route}: unexpected error ({redact_secrets(str(e))})")

    log(
        "INFO",
        (
            f"Snapshot ready: {csvname.name} | routes={stats['routes_total']} "
            f"with_data={stats['routes_with_data']} empty={stats['empty_routes']} "
            f"skipped={stats['routes_skipped']} invalid={stats['invalid_routes']} "
            f"route_errors={stats['route_errors']} item_errors={stats['item_errors']} "
            f"rows={stats['rows_written']}"
        ),
    )

    return csvname

def run(cmd, env=None):
    log("INFO", "RUN: " + redact_secrets(" ".join(map(str, cmd))))
    p = subprocess.run(cmd, check=False, capture_output=True, text=True, env=env)
    if p.stdout and p.stdout.strip():
        print(redact_secrets(p.stdout.strip()))
    if p.stderr and p.stderr.strip():
        print(redact_secrets(p.stderr.strip()))
    if p.returncode != 0:
        # Keep the command but not the raw output in the exception; output was already
        # printed above in redacted form.
        raise subprocess.CalledProcessError(p.returncode, cmd)
    return p

def _basic_auth_value(gh_token):
    return base64.b64encode(f"x-access-token:{gh_token}".encode()).decode()

def git_auth_env(gh_token):
    """Environment that authenticates git to github.com without putting the token
    in a URL, on the command line, or in .git/config.

    Uses git's GIT_CONFIG_COUNT/KEY/VALUE mechanism to set a per-process
    http.extraheader; it exists only for the lifetime of the git subprocess.
    """
    env = os.environ.copy()
    index = int(env.get("GIT_CONFIG_COUNT", "0") or 0)
    env[f"GIT_CONFIG_KEY_{index}"] = "http.https://github.com/.extraheader"
    env[f"GIT_CONFIG_VALUE_{index}"] = f"Authorization: Basic {_basic_auth_value(gh_token)}"
    env["GIT_CONFIG_COUNT"] = str(index + 1)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env

def push_to_github(csvfile: Path, gh_token, gh_repo):
    repo_url = f"https://github.com/{gh_repo}.git"
    auth_env = git_auth_env(gh_token)
    CLONE_DIR.parent.mkdir(parents=True, exist_ok=True)

    if (CLONE_DIR / ".git").is_dir():
        log("INFO", f"Using existing data repo clone at {CLONE_DIR}")
        run(["git", "-C", str(CLONE_DIR), "remote", "set-url", "origin", repo_url])
        run(["git", "-C", str(CLONE_DIR), "pull", "origin"], env=auth_env)
    else:
        log("INFO", f"Cloning data repo into {CLONE_DIR}")
        shutil.rmtree(CLONE_DIR, ignore_errors=True)
        run(["git", "clone", repo_url, str(CLONE_DIR)], env=auth_env)

    dst = CLONE_DIR / csvfile.name
    shutil.copy2(csvfile, dst)

    status = run(["git", "-C", str(CLONE_DIR), "status", "--porcelain"]).stdout.strip()
    if not status:
        log("INFO", f"No data changes to commit for {csvfile.name}")
        return

    run(["git", "-C", str(CLONE_DIR), "add", csvfile.name])
    run(["git", "-C", str(CLONE_DIR), "commit", "-m", f"add {csvfile.name}"])  # no emoji
    run(["git", "-C", str(CLONE_DIR), "push", "origin", "HEAD"], env=auth_env)
    log("INFO", f"Pushed snapshot: {csvfile.name}")

def main():
    try:
        push = push_enabled()
        env = validate_required_env(push=push)
        csvfile = collect_flight_data(api_token=env["MARKER"])
        if push:
            push_to_github(csvfile, gh_token=env["GH_TOKEN"], gh_repo=env["GH_REPO"])
        else:
            log("INFO", "GitHub push disabled; snapshot saved locally")
        log("INFO", "Collection job finished successfully")
    except Exception as error:  # noqa: BLE001 - top-level handler logs redacted error, exits 1
        log("ERROR", f"Collection job failed: {redact_secrets(str(error))}")
        # Print a redacted traceback instead of re-raising: an uncaught exception
        # would write the raw (unredacted) message to stderr/task.log.
        print(redact_secrets(traceback.format_exc()), file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
