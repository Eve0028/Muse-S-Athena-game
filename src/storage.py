"""
Persistence helpers.

Stores calibration records (JSON) and per-race results (CSV) under ``data/``.
Each calibration is appended with its nickname and timestamp; each finished race
is appended as one CSV row so progress can be tracked over time.

All player-supplied text (nicknames) is validated (see :func:`is_valid_nick`)
before use and CSV values are guarded against spreadsheet formula injection.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime
from typing import Dict, List, Optional

DATA_DIR = "data"
CALIBRATION_FILE = os.path.join(DATA_DIR, "calibrations.json")
RACES_FILE = os.path.join(DATA_DIR, "races.csv")

_RACE_FIELDS = [
    "timestamp", "nick", "winner", "time_s", "mean_focus",
    "min_focus", "max_focus", "boost_pct", "low_anchor", "high_anchor", "method",
]

# Nickname validation. Kept deliberately strict as a sanity check against
# malicious input (path/formula injection, control characters, oversized data).
MAX_NICK_LEN = 16
_NICK_EXTRA_CHARS = frozenset(" _-")

# Leading characters that spreadsheet apps may interpret as a formula.
_CSV_INJECTION_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _ensure_dir() -> None:
    """
    Create the data directory if it does not exist.
    """
    os.makedirs(DATA_DIR, exist_ok=True)


def is_valid_nick(nick: str) -> bool:
    """
    Validate a player nickname as a sanity check against malicious input.

    A valid nickname is a non-empty, at-most :data:`MAX_NICK_LEN` character
    string containing only alphanumeric characters (Unicode letters/digits are
    allowed, so accented names work), spaces, underscores or hyphens.

    :param nick: Raw nickname to validate.
    :return: True if the nickname is safe to store and display.
    """
    if not isinstance(nick, str):
        return False
    nick = nick.strip()
    if not 1 <= len(nick) <= MAX_NICK_LEN:
        return False
    return all(ch.isalnum() or ch in _NICK_EXTRA_CHARS for ch in nick)


def _csv_safe(value):
    """
    Neutralise potential CSV/spreadsheet formula injection in a value.

    :param value: Value about to be written to a CSV cell.
    :return: The value, prefixed with an apostrophe if it could be read as a
        formula by a spreadsheet application.
    """
    if isinstance(value, str) and value and value[0] in _CSV_INJECTION_PREFIXES:
        return "'" + value
    return value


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


def load_calibrations() -> List[Dict]:
    """
    Load all stored calibration records.

    :return: List of calibration records (empty if none or unreadable).
    """
    if not os.path.exists(CALIBRATION_FILE):
        return []
    try:
        with open(CALIBRATION_FILE, "r", encoding="utf-8") as handle:
            records = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return []
    return records if isinstance(records, list) else []


def get_users(method: Optional[str] = None) -> List[str]:
    """
    List distinct nicknames that have a stored calibration, most recent first.

    :param method: If given, only include users calibrated with this method.
    :return: Ordered list of unique nicknames.
    """
    users: List[str] = []
    for record in reversed(load_calibrations()):
        if method is not None and record.get("method") != method:
            continue
        nick = record.get("nick")
        if isinstance(nick, str) and nick not in users:
            users.append(nick)
    return users


def get_latest_calibration(
    nick: str, method: Optional[str] = None
) -> Optional[Dict]:
    """
    Return the most recent calibration record for a nickname.

    :param nick: Nickname to look up.
    :param method: If given, only match calibrations for this method.
    :return: The latest matching record, or None if there is none.
    """
    for record in reversed(load_calibrations()):
        if record.get("nick") != nick:
            continue
        if method is not None and record.get("method") != method:
            continue
        return record
    return None


def user_exists(nick: str, method: Optional[str] = None) -> bool:
    """
    Report whether a nickname already has a stored calibration.

    :param nick: Nickname to check.
    :param method: If given, only consider calibrations for this method.
    :return: True if a matching calibration exists.
    """
    return get_latest_calibration(nick, method) is not None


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
        writer.writerow(
            {key: _csv_safe(record.get(key, "")) for key in _RACE_FIELDS}
        )


def log_result(game: str, record: Dict) -> None:
    """
    Append a finished-round record to a per-game results CSV.

    The CSV is stored at ``data/results_<game>.csv`` and its header is inferred
    from the record's keys on first write, so each game can log its own fields.

    :param game: Game identifier used in the filename (e.g. "telekinesis").
    :param record: Mapping of column name to value for this round.
    """
    _ensure_dir()
    path = os.path.join(DATA_DIR, f"results_{game}.csv")

    # Keep appends aligned with an existing file's header; new keys are ignored
    # for old files (avoids column drift), a fresh file uses the record's keys.
    fieldnames = list(record.keys())
    write_header = not os.path.exists(path)
    if not write_header:
        with open(path, "r", newline="", encoding="utf-8") as handle:
            header = next(csv.reader(handle), None)
        if header:
            fieldnames = header

    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=fieldnames, extrasaction="ignore"
        )
        if write_header:
            writer.writeheader()
        writer.writerow(
            {key: _csv_safe(record.get(key, "")) for key in fieldnames}
        )
