"""AIS data loader — plug in real vessel-tracking data here.

Expected input format (CSV or NDJSON):
    mmsi, timestamp, lat, lon, speed, heading, status, vessel_name

Set the environment variable AIS_DATA_PATH to a local file, or
AIS_API_KEY + AIS_API_URL to pull from a live feed.
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Iterator, List

from simulation.agent import Tanker, TankerStatus


AIS_DATA_PATH = os.getenv("AIS_DATA_PATH", "")
AIS_API_URL   = os.getenv("AIS_API_URL", "")
AIS_API_KEY   = os.getenv("AIS_API_KEY", "")

_STATUS_MAP = {
    "0":  TankerStatus.TRANSITING,   # under way using engine
    "1":  TankerStatus.ANCHORED,
    "5":  TankerStatus.UNLOADING,    # moored
    "8":  TankerStatus.LOADING,      # moored
}


# ---------------------------------------------------------------------------
# File-based loader
# ---------------------------------------------------------------------------

def _records_from_csv(path: Path) -> Iterator[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        yield from reader


def _records_from_ndjson(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def load_from_file(path: str | Path | None = None) -> List[Tanker]:
    """Load tankers from a local AIS snapshot file (CSV or NDJSON)."""
    p = Path(path or AIS_DATA_PATH)
    if not p.exists():
        raise FileNotFoundError(f"AIS data file not found: {p}")

    if p.suffix.lower() == ".csv":
        records = list(_records_from_csv(p))
    else:
        records = list(_records_from_ndjson(p))

    return [_record_to_tanker(r) for r in records]


def _record_to_tanker(record: dict) -> Tanker:
    status_code = str(record.get("status", "0"))
    return Tanker(
        name=record.get("vessel_name") or record.get("name") or f"MMSI-{record['mmsi']}",
        mmsi=str(record.get("mmsi", "")),
        lat=float(record.get("lat", 0.0)),
        lon=float(record.get("lon", 0.0)),
        speed_knots=float(record.get("speed", 14.0)),
        status=_STATUS_MAP.get(status_code, TankerStatus.IDLE),
    )


# ---------------------------------------------------------------------------
# Live API loader (stub — fill in with your provider's SDK)
# ---------------------------------------------------------------------------

def load_from_api(
    bbox: tuple[float, float, float, float] | None = None,
    vessel_type: str = "tanker",
) -> List[Tanker]:
    """Pull live positions from an AIS REST API.

    bbox: (min_lat, min_lon, max_lat, max_lon)
    Requires AIS_API_URL and AIS_API_KEY environment variables.
    """
    if not AIS_API_URL or not AIS_API_KEY:
        raise EnvironmentError(
            "Set AIS_API_URL and AIS_API_KEY environment variables to use the live feed."
        )

    # --- Replace this block with your provider's actual call ---
    # import httpx
    # params = {"apikey": AIS_API_KEY, "type": vessel_type}
    # if bbox:
    #     params["bbox"] = ",".join(map(str, bbox))
    # resp = httpx.get(AIS_API_URL, params=params, timeout=30)
    # resp.raise_for_status()
    # records = resp.json()["vessels"]
    # return [_record_to_tanker(r) for r in records]
    raise NotImplementedError("Implement load_from_api with your AIS provider's SDK.")
