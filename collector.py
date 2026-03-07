#!/usr/bin/env python3
import os, csv, shutil, subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
import requests
from dotenv import load_dotenv

# Always anchor paths to this script's folder
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")   # <-- IMPORTANT

API_TOKEN  = os.getenv("MARKER")
GH_TOKEN   = os.getenv("GH_TOKEN")
GH_REPO    = os.getenv("GH_REPO")  # e.g. "rihua-tech/flight-price-data"

# Fail fast so you SEE the issue
missing = [k for k,v in {"MARKER":API_TOKEN, "GH_TOKEN":GH_TOKEN, "GH_REPO":GH_REPO}.items() if not v]
if missing:
    raise RuntimeError(f"Missing env vars: {missing}. Check .env location and values.")

RUNTIME_DIR = BASE_DIR / "runtime"
LOCAL_OUTPUT_DIR = RUNTIME_DIR / "snapshots"
CLONE_DIR  = RUNTIME_DIR / "temp_flight_data"
CURRENCY   = "usd"
MARKET     = "us"
DAYS_AHEAD = 150

HOT_CITIES = ["NYC","LHR","DXB","TYO","SIN","CDG","LAX","HND","SYD","MIA"]

def collect_flight_data(days_ahead=DAYS_AHEAD):
    today       = date.today()
    search_date = today.isoformat()
    cutoff      = today + timedelta(days=days_ahead)

    LOCAL_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csvname = LOCAL_OUTPUT_DIR / f"flight_prices_{search_date}.csv"
    with open(csvname, "w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow(["origin","destination","search_date","depart_date","price"])

        for origin in HOT_CITIES:
            for dest in HOT_CITIES:
                if origin == dest:
                    continue

                url = (
                    "https://api.travelpayouts.com/aviasales/v3/get_latest_prices"
                    f"?origin={origin}&destination={dest}"
                    f"&currency={CURRENCY}&market={MARKET}"
                    "&period_type=year"
                    f"&token={API_TOKEN}"
                )

                try:
                    r = requests.get(url, timeout=10).json()
                    if r.get("success") and r.get("data"):
                        for item in r["data"]:
                            dep = datetime.fromisoformat(item["depart_date"]).date()
                            if dep <= cutoff:
                                w.writerow([origin, dest, search_date, dep.isoformat(), item["value"]])
                except Exception as e:
                    print("API error:", e)

    return csvname

def run(cmd):
    # capture output so Task Scheduler logs show real errors
    print("RUN:", " ".join(map(str, cmd)))
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.stdout:
        print(p.stdout)
    if p.stderr:
        print(p.stderr)
    p.check_returncode()
    return p

def push_to_github(csvfile: Path):
    repo_url = f"https://x-access-token:{GH_TOKEN}@github.com/{GH_REPO}.git"
    CLONE_DIR.parent.mkdir(parents=True, exist_ok=True)

    if (CLONE_DIR / ".git").is_dir():
        run(["git", "-C", str(CLONE_DIR), "pull"])
    else:
        shutil.rmtree(CLONE_DIR, ignore_errors=True)
        run(["git", "clone", repo_url, str(CLONE_DIR)])

    dst = CLONE_DIR / csvfile.name
    shutil.copy2(csvfile, dst)

    status = run(["git", "-C", str(CLONE_DIR), "status", "--porcelain"]).stdout.strip()
    if not status:
        print("nothing to commit")
        return

    run(["git", "-C", str(CLONE_DIR), "add", csvfile.name])
    run(["git", "-C", str(CLONE_DIR), "commit", "-m", f"add {csvfile.name}"])  # no emoji
    run(["git", "-C", str(CLONE_DIR), "push"])
    print("pushed OK")

if __name__ == "__main__":
    csvfile = collect_flight_data()
    push_to_github(csvfile)
