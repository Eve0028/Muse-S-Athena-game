"""
Persistence helpers.

Stores calibration records (JSON) and per-race results (CSV) under ``data/``.
Each calibration is appended with its nickname and timestamp; each finished race
is appended as one CSV row so progress can be tracked over time.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime
from typing import Dict, List

DATA_DIR = "data"
CALIBRATION_FILE = os.path.join(DATA_DIR, "calibrations.json")
RACES_FILE = os.path.join(DATA_DIR, "races.csv")

_RACE_FIELDS = [
    "timestamp", "nick", "winner", "time_s", "mean_focus",
    "min_focus", "max_focus", "boost_pct", "low_anchor", "high_anchor", "method",
]


def _ensure_dir() -> None:
    """
    Create the data directory if it does not exist.
    """
    os.makedirs(DATA_DIR, exist_ok=True)


def save_calibration(nick: str, low: float, high: float, method: str) -> None:
    """
    Append a calibration record to the JSON store.

    :param nick: Player nickname.
    :param low: Low anchor (raw metric mapped to focus 0).
    :param high: High anchor (raw metric mapped to focus 1).
    :param method: Focus method used ("mlmodel" or "ratio").
    """
    _ensure_dir()
    records: List[Dict] = []
    if os.path.exists(CALIBRATION_FILE):
        try:
            with open(CALIBRATION_FILE, "r", encoding="utf-8") as handle:
                records = json.load(handle)
        except (json.JSONDecodeError, OSError):
            records = []

    records.append({
        "nick": nick,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "low_anchor": round(low, 6),
        "high_anchor": round(high, 6),
        "method": method,
    })

    with open(CALIBRATION_FILE, "w", encoding="utf-8") as handle:
        json.dump(records, handle, indent=2, ensure_ascii=False)


def log_race(record: Dict) -> None:
    """
    Append a finished-race record to the CSV log.

    :param record: Mapping with keys matching the CSV fields.
    """
    _ensure_dir()
    write_header = not os.path.exists(RACES_FILE)
    with open(RACES_FILE, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=_RACE_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow({key: record.get(key, "") for key in _RACE_FIELDS})
