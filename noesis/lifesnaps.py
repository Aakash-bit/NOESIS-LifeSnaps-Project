from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from noesis.paths import BRONZE_DIR, GOLD_DIR, KG_DIR, RAW_DIR, ROOT, RUNS_DIR, SCRIPTS_DIR, SILVER_DIR

STEPS = [
    ("01_inspect_lifesnaps.py", "Profile the raw CSV files"),
    ("02_create_bronze.py", "Copy raw files to Bronze Parquet"),
    ("03_validate_data.py", "Validate dates and hours"),
    ("04_investigate_duplicates.py", "Investigate duplicate rows"),
    ("05_create_silver.py", "Build Silver tables"),
    ("06_verify_silver.py", "Verify Silver"),
    ("07_create_gold.py", "Build Gold analysis tables"),
    ("08_verify_gold.py", "Verify Gold"),
    ("09_assign_participant_names.py", "Assign participant display names"),
]
GRAPH_STEP = ("11_build_knowledge_graph.py", "Rebuild the knowledge graph")

STEM = "{granularity}_fitbit_sema_df_unprocessed"
LAYER_FILES = {
    "Raw files": lambda g: RAW_DIR / g / f"{STEM.format(granularity=g)}.csv",
    "Bronze": lambda g: BRONZE_DIR / g / f"{STEM.format(granularity=g)}.parquet",
    "Silver": lambda g: SILVER_DIR / g / f"{STEM.format(granularity=g)}_silver.parquet",
    "Gold": lambda g: GOLD_DIR / f"{g}_analytics.parquet",
}
LAYER_ROLES = {
    "Raw files": "Original CSV exports, untouched",
    "Bronze": "Parquet copy with source and load time",
    "Silver": "Typed, validated, duplicates handled",
    "Gold": "Analysis tables used by the app",
    "Knowledge graph": "RDF with the NOESIS ontology",
}
GRAPH_FILE = KG_DIR / "data.nt"
CACHE_META = KG_DIR / "cache_metadata.json"
STATS_CACHE = RUNS_DIR / "lifesnaps_counts.json"
RUN_LOG = RUNS_DIR / "lifesnaps.json"


def _line_count(path: Path) -> int:
    with path.open("rb") as handle:
        return sum(chunk.count(b"\n") for chunk in iter(lambda: handle.read(1 << 22), b""))


def _cached_line_count(path: Path) -> int | None:
    if not path.exists():
        return None
    stat = path.stat()
    key = f"{path.relative_to(ROOT).as_posix()}|{stat.st_size}|{stat.st_mtime_ns}"
    cache = json.loads(STATS_CACHE.read_text(encoding="utf-8")) if STATS_CACHE.exists() else {}
    if key not in cache:
        cache = {k: v for k, v in cache.items() if not k.startswith(key.split("|")[0] + "|")}
        cache[key] = _line_count(path)
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        STATS_CACHE.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    return cache[key]


def _shape(path: Path, layer: str) -> tuple[int, int] | None:
    if not path.exists():
        return None
    if layer == "Raw files":
        rows = _cached_line_count(path)
        return (rows - 1 if rows else 0), None
    meta = pq.ParquetFile(path).metadata
    return meta.num_rows, meta.num_columns


def graph_metadata() -> dict:
    meta = json.loads(CACHE_META.read_text(encoding="utf-8")) if CACHE_META.exists() else {}
    meta["triples"] = _cached_line_count(GRAPH_FILE)
    meta["size_bytes"] = GRAPH_FILE.stat().st_size if GRAPH_FILE.exists() else None
    meta["modified"] = (datetime.fromtimestamp(GRAPH_FILE.stat().st_mtime)
                        if GRAPH_FILE.exists() else None)
    return meta


def layer_status() -> list[dict]:
    layers = []
    for layer, locate in LAYER_FILES.items():
        daily, hourly = locate("daily"), locate("hourly")
        layers.append({
            "name": layer, "role": LAYER_ROLES[layer],
            "daily": _shape(daily, layer), "hourly": _shape(hourly, layer),
            "modified": max((datetime.fromtimestamp(p.stat().st_mtime) for p in (daily, hourly) if p.exists()),
                            default=None),
        })
    graph = graph_metadata()
    layers.append({
        "name": "Knowledge graph", "role": LAYER_ROLES["Knowledge graph"],
        "triples": graph.get("triples"),
        "activities": (graph.get("daily_activities") or 0) + (graph.get("hourly_activities") or 0),
        "modified": graph.get("modified"),
    })
    return layers


def quality_summary() -> pd.DataFrame | None:
    path = GOLD_DIR / "data_quality_summary.csv"
    return pd.read_csv(path) if path.exists() else None


def last_run() -> dict | None:
    return json.loads(RUN_LOG.read_text(encoding="utf-8")) if RUN_LOG.exists() else None


def run_steps(steps, progress=None) -> dict:
    report = progress or (lambda index, step, status: None)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    results = []
    for index, (script, label) in enumerate(steps):
        report(index, label, "running")
        began = time.perf_counter()
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS_DIR / script)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        output = (completed.stdout or "") + (completed.stderr or "")
        log_file = RUNS_DIR / f"lifesnaps_{Path(script).stem}.log"
        log_file.write_text(output, encoding="utf-8")
        status = "done" if completed.returncode == 0 else "failed"
        results.append({"script": script, "label": label, "status": status,
                        "duration_s": round(time.perf_counter() - began, 1),
                        "log": log_file.name, "tail": output.strip().splitlines()[-3:]})
        report(index, label, status)
        if status == "failed":
            break
    run = {"started_at": started.isoformat(timespec="seconds"),
           "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "steps": results, "ok": all(r["status"] == "done" for r in results) and len(results) == len(steps)}
    previous = last_run() or {}
    if steps == [GRAPH_STEP]:
        run = {**previous, "graph": run}
    elif previous.get("graph"):
        run["graph"] = previous["graph"]
    RUN_LOG.write_text(json.dumps(run, indent=2), encoding="utf-8")
    return run
