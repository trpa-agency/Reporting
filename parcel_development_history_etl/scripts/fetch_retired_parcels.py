"""
fetch_retired_parcels.py - pull the api.laketahoeinfo.org /parcels feed and
write a CSV of parcels where RetiredFromDevelopment == 'Yes'.

The api.laketahoeinfo.org REST API is distinct from the older
www.laketahoeinfo.org/WebServices/* endpoints (LTINFO_BASE_URL / LTINFO_API_KEY
in config.py). It uses an x-api-key header; the token lives in .env as
LTINFO_PARCELS_API_KEY.

Usage:
    PYTHONIOENCODING=utf-8 \\
      "C:/Program Files/ArcGIS/Pro/bin/Python/envs/arcgispro-py3/python.exe" \\
      parcel_development_history_etl/scripts/fetch_retired_parcels.py

Output:
    data/processed_data/retired_parcels_YYYYMMDD.csv
"""
from __future__ import annotations

import csv
import os
import sys
from datetime import date
from pathlib import Path

import requests

# Repo-relative import: make `from config import ...` and `from utils import ...`
# resolve regardless of where this is invoked from.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import get_logger  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_env(path: Path) -> None:
    """Minimal .env loader - avoids the python-dotenv dependency."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env(REPO_ROOT / ".env")

API_URL = "https://api.laketahoeinfo.org/parcels"
TOKEN_VAR = "LTINFO_PARCELS_API_KEY"
OUT_DIR = REPO_ROOT / "data" / "processed_data"
OUT_PATH = OUT_DIR / f"retired_parcels_{date.today():%Y%m%d}.csv"
TIMEOUT = 300  # single shot returns ~40 MB

log = get_logger("fetch_retired_parcels")


def main() -> int:
    token = os.environ.get(TOKEN_VAR, "").strip()
    if not token:
        log.error("%s not set in .env", TOKEN_VAR)
        return 1

    log.info("GET %s", API_URL)
    r = requests.get(API_URL, headers={"x-api-key": token}, timeout=TIMEOUT)
    r.raise_for_status()
    rows = r.json()
    log.info("fetched %d parcels", len(rows))

    retired = [r for r in rows if r.get("RetiredFromDevelopment") == "Yes"]
    log.info("retired=Yes: %d parcels (%.1f%%)", len(retired), 100 * len(retired) / max(len(rows), 1))

    if not retired:
        log.warning("no retired parcels in response; nothing to write")
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys())  # preserve API field order
    with OUT_PATH.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(retired)
    log.info("wrote %s (%d rows, %d cols)", OUT_PATH, len(retired), len(fields))
    return 0


if __name__ == "__main__":
    sys.exit(main())
