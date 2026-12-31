"""
json_store.py
Lightweight JSON-file data store used in place of a database.
Provides atomic-ish read/write with a simple in-process lock so
concurrent Flask requests don't corrupt files.
"""

import json
import os
import threading
from datetime import datetime

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")


def _lock_for(path):
    with _LOCKS_GUARD:
        if path not in _LOCKS:
            _LOCKS[path] = threading.Lock()
        return _LOCKS[path]


def _full_path(filename):
    return os.path.join(DATA_DIR, filename)


def read_json(filename, default=None):
    """Read a JSON file from the data directory. Returns `default` if missing."""
    path = _full_path(filename)
    lock = _lock_for(path)
    with lock:
        if not os.path.exists(path):
            return default if default is not None else []
        with open(path, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return default if default is not None else []


def write_json(filename, data):
    """Write data to a JSON file atomically (write to temp file, then replace)."""
    path = _full_path(filename)
    lock = _lock_for(path)
    with lock:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
        os.replace(tmp_path, path)
    return data


def next_id(records, key="id"):
    """Generate the next integer id for a list-of-dict record store."""
    if not records:
        return 1
    return max(r.get(key, 0) for r in records) + 1


def now_iso():
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


def append_record(filename, record, id_key="id"):
    records = read_json(filename, default=[])
    if id_key not in record:
        record[id_key] = next_id(records, id_key)
    records.append(record)
    write_json(filename, records)
    return record
