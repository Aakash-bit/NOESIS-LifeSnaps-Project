from __future__ import annotations

import json
import os
import re
import tempfile

import pandas as pd
from rdflib import Graph

import rdf_kg
from noesis.paths import DEMO_DIR, GOLD_DIR, KG_DIR

DEFAULT_PARTICIPANT = "DEMO_NOESIS_001"
KEYS = {"daily": ["id", "date"], "hourly": ["id", "date", "hour"]}
FIELDS = {
    "daily": [("steps", "Steps", 0.0, 1.0), ("calories", "Calories", 0.0, 1.0),
              ("distance", "Distance", 0.0, 0.1), ("resting_hr", "Resting heart rate (bpm)", 20.0, 1.0),
              ("minutesAsleep", "Time asleep (min)", 0.0, 1.0), ("minutesAwake", "Time awake (min)", 0.0, 1.0),
              ("sleep_efficiency", "Sleep efficiency (%)", 0.0, 1.0), ("stress_score", "Stress score", 0.0, 1.0)],
    "hourly": [("steps", "Steps", 0.0, 1.0), ("calories", "Calories", 0.0, 1.0),
               ("distance", "Distance", 0.0, 0.1), ("bpm", "Heart rate (bpm)", 20.0, 1.0),
               ("temperature", "Temperature", None, 0.1)],
}
GRAPH_FILE = KG_DIR / "data.nt"
CACHE_META = KG_DIR / "cache_metadata.json"
CHANGES = DEMO_DIR / "graph_changes.json"
TYPE = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
ACTIVITY_TYPES = {"daily": f"<{rdf_kg.NOES.DailyActivity}>", "hourly": f"<{rdf_kg.NOES.HourlyActivity}>"}
COUNT_KEYS = {"daily": "daily_activities", "hourly": "hourly_activities"}


def _paths(granularity: str) -> dict:
    return {
        "input": DEMO_DIR / "input" / f"new_{granularity}_records.csv",
        "bronze": DEMO_DIR / "bronze" / f"{granularity}_demo_bronze.parquet",
        "silver": DEMO_DIR / "silver" / f"{granularity}_demo_silver.parquet",
        "gold": DEMO_DIR / "gold" / f"{granularity}_analytics_demo.parquet",
        "production": GOLD_DIR / f"{granularity}_analytics.parquet",
    }


def test_records(granularity: str) -> pd.DataFrame:
    path = _paths(granularity)["input"]
    if not path.exists():
        return pd.DataFrame(columns=KEYS[granularity])
    frame = pd.read_csv(path)
    frame["id"] = frame["id"].astype(str)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    return frame


def record_keys(granularity: str, frame: pd.DataFrame) -> pd.Series:
    text = frame["id"].astype(str) + "|" + pd.to_datetime(frame["date"]).dt.strftime("%Y-%m-%d")
    if granularity == "hourly":
        text += "|" + pd.to_numeric(frame["hour"]).astype(int).astype(str)
    return text


def _write_layers(granularity: str, records: pd.DataFrame, columns: list[str]) -> None:
    paths = _paths(granularity)
    for key in ("input", "bronze", "silver", "gold"):
        paths[key].parent.mkdir(parents=True, exist_ok=True)
    records = records.reindex(columns=columns)
    records["date"] = pd.to_datetime(records["date"]).dt.strftime("%Y-%m-%d")
    if "quality_flag" in records:
        records["quality_flag"] = records["quality_flag"].fillna("valid")
    records.to_parquet(paths["bronze"], index=False)
    records.to_parquet(paths["silver"], index=False)
    production = pd.read_parquet(paths["production"])
    combined = pd.concat([production, records], ignore_index=True)
    combined["date"] = pd.to_datetime(combined["date"])
    combined = combined.sort_values(["date", *(["hour"] if granularity == "hourly" else [])])
    combined.reset_index(drop=True).to_parquet(paths["gold"], index=False)
    records.to_csv(paths["input"], index=False)


def add_test_record(granularity: str, record: dict) -> int:
    paths = _paths(granularity)
    production = pd.read_parquet(paths["production"])
    incoming = pd.DataFrame([record])
    incoming["date"] = pd.to_datetime(incoming["date"], errors="coerce")
    if incoming["date"].isna().any():
        raise ValueError("Enter a valid date.")
    if not str(record.get("id", "")).strip():
        raise ValueError("Enter a participant ID.")
    if granularity == "hourly" and not 0 <= int(record["hour"]) <= 23:
        raise ValueError("The hour must be a whole number from 0 to 23.")

    key = record_keys(granularity, incoming).iloc[0]
    if key in set(record_keys(granularity, production)):
        raise ValueError("LifeSnaps already has a record for this participant and time. "
                         "Pick another date or participant.")
    existing = test_records(granularity)
    if not existing.empty and key in set(record_keys(granularity, existing)):
        raise ValueError("A test record already exists for this participant and time.")

    records = pd.concat([existing, incoming], ignore_index=True)
    _write_layers(granularity, records, list(production.columns))
    return _sync_graph(granularity, added=[record], removed=[])


def remove_test_records(granularity: str, keys: list[str] | None = None) -> int:
    existing = test_records(granularity)
    if existing.empty:
        return 0
    key_text = record_keys(granularity, existing)
    selected = existing[key_text.isin(keys)] if keys is not None else existing
    if selected.empty:
        return 0
    remaining = existing[~key_text.isin(record_keys(granularity, selected))]
    if remaining.empty:
        for key in ("input", "bronze", "silver", "gold"):
            _paths(granularity)[key].unlink(missing_ok=True)
    else:
        columns = list(pd.read_parquet(_paths(granularity)["production"]).columns)
        _write_layers(granularity, remaining, columns)
    _sync_graph(granularity, added=[], removed=selected.to_dict("records"))
    return len(selected)


def _activity_iri(granularity: str, record: dict) -> str:
    if granularity == "daily":
        return f"<{rdf_kg.daily_uri(record['id'], record['date'])}>"
    return f"<{rdf_kg.hourly_uri(record['id'], record['date'], record['hour'])}>"


def _record_lines(granularity: str, record: dict) -> list[str]:
    graph = Graph()
    add = rdf_kg.add_daily if granularity == "daily" else rdf_kg.add_hourly
    add(graph, record, rdf_kg.DATASET_DEMO, "append")
    return [line for line in graph.serialize(format="nt").splitlines() if line.strip()]


def _record_key(granularity: str, record: dict) -> str:
    day = pd.to_datetime(record["date"]).strftime("%Y-%m-%d")
    hour = f"|{int(record['hour'])}" if granularity == "hourly" else ""
    return f"{granularity}|{record['id']}|{day}{hour}"


def _split_lines(granularity: str, record: dict) -> tuple[list[str], list[str]]:
    activity = _activity_iri(granularity, record)
    own, shared = [], []
    for line in _record_lines(granularity, record):
        subject = line.split(" ", 1)[0]
        belongs = subject == activity or subject.startswith(activity[:-1] + "/") or line.endswith(f"{activity} .")
        (own if belongs else shared).append(line)
    return own, shared


def _load_changes() -> dict:
    if CHANGES.exists():
        return json.loads(CHANGES.read_text(encoding="utf-8"))
    return {"introduced": [], "records": {}}


def _sync_graph(granularity: str, added: list[dict], removed: list[dict]) -> int:
    if not GRAPH_FILE.exists():
        return 0
    changes = _load_changes()
    activities = {_activity_iri(granularity, r) for r in [*added, *removed]}
    activity_ends = tuple(f"{a} ." for a in activities)
    prefixes = tuple(a[:-1] + "/" for a in activities)
    new_lines, shared_new = {}, set()
    for record in added:
        own, shared = _split_lines(granularity, record)
        changes["records"][_record_key(granularity, record)] = shared
        new_lines.update(dict.fromkeys(own + shared))
        shared_new.update(shared)
    for record in removed:
        changes["records"].pop(_record_key(granularity, record), None)
    still_needed = {line for lines in changes["records"].values() for line in lines}
    drop = set(changes["introduced"]) - still_needed

    subjects = {a[1:-1] for a in activities} | {line.split(" ", 1)[0][1:-1] for line in [*new_lines, *drop]}
    marker = re.compile(b"|".join(re.escape(s.encode("utf-8")) for s in sorted(subjects)))
    type_prefix = f"{TYPE} {ACTIVITY_TYPES[granularity]}"
    present, removed_activities = set(), 0

    def keep(line: bytes) -> bool:
        nonlocal removed_activities
        if not marker.search(line):
            return True
        text = line.decode("utf-8").rstrip("\n")
        subject, _, rest = text.partition(" ")
        if subject in activities or subject.startswith(prefixes) or text.endswith(activity_ends):
            removed_activities += rest.startswith(type_prefix)
            return False
        if text in drop:
            return False
        if text in new_lines:
            present.add(text)
        return True

    fd, temp_name = tempfile.mkstemp(prefix="data_", suffix=".nt.tmp", dir=str(KG_DIR))
    with os.fdopen(fd, "wb") as out, GRAPH_FILE.open("rb") as source:
        pending = b""
        for chunk in iter(lambda: source.read(1 << 24), b""):
            block = pending + chunk
            cut = block.rfind(b"\n") + 1
            block, pending = block[:cut], block[cut:]
            if not marker.search(block):
                out.write(block)
                continue
            out.write(b"".join(line for line in block.splitlines(keepends=True) if keep(line)))
        if pending and keep(pending):
            out.write(pending if pending.endswith(b"\n") else pending + b"\n")
        appended = [line for line in new_lines if line not in present]
        out.write("".join(line + "\n" for line in appended).encode("utf-8"))
    os.replace(temp_name, GRAPH_FILE)

    changes["introduced"] = sorted((set(changes["introduced"]) - drop) | (shared_new - present))
    if changes["records"] or changes["introduced"]:
        CHANGES.parent.mkdir(parents=True, exist_ok=True)
        CHANGES.write_text(json.dumps(changes, indent=2), encoding="utf-8")
    else:
        CHANGES.unlink(missing_ok=True)

    added_activities = sum(1 for line in appended if line.split(" ", 1)[1].startswith(type_prefix))
    if CACHE_META.exists():
        meta = json.loads(CACHE_META.read_text(encoding="utf-8"))
        key = COUNT_KEYS[granularity]
        meta[key] = meta.get(key, 0) + added_activities - removed_activities
        meta["cache_size_bytes"] = GRAPH_FILE.stat().st_size
        CACHE_META.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return len(appended)
