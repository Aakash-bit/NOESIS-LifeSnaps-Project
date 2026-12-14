from __future__ import annotations

import io
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd

from noesis.datasets import LIFESNAPS_SLUG
from noesis.paths import DATASETS_DIR

ROLES = ["Participant ID", "Time", "Measurement", "Participant attribute", "Ignore"]
TIME_KINDS = {"Date": "date", "Date and time": "datetime", "Day number": "day"}
KEPT_FLAGS = ("valid", "conflicting_duplicate")

NOES = "http://noesis-project.org/ontology#"
DATA = "http://noesis-project.org/data/"
SOSA = "http://www.w3.org/ns/sosa/"
PROV = "http://www.w3.org/ns/prov#"
DCT = "http://purl.org/dc/terms/"
XSD = "http://www.w3.org/2001/XMLSchema#"
RDF_TYPE = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
RDFS_LABEL = "<http://www.w3.org/2000/01/rdf-schema#label>"

_ID_NAME = re.compile(r"(?:^|[_\s])(?:id|participant|subject|user|patient)|prtcpt", re.I)
_TIME_NAME = re.compile(r"date|time|day|timestamp", re.I)
_YEAR = re.compile(r"\d{4}")


def read_csv(source) -> pd.DataFrame:
    return pd.read_csv(source, dtype=str, skipinitialspace=True)


def _present(values: pd.Series) -> pd.Series:
    text = values.dropna().astype(str).str.strip()
    return text[text != ""]


def infer_type(values: pd.Series) -> str:
    present = _present(values)
    if present.empty:
        return "Empty"
    numbers = pd.to_numeric(present, errors="coerce")
    if numbers.notna().mean() >= 0.95:
        return "Integer" if (numbers.dropna() % 1 == 0).all() else "Decimal"
    sample = present.head(200)
    if sample.str.contains(_YEAR).mean() >= 0.9:
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed").dropna()
        if len(parsed) >= 0.9 * len(sample):
            return "Date and time" if (parsed != parsed.dt.normalize()).any() else "Date"
    return "Text"


def _examples(values: pd.Series, kind: str) -> str:
    present = _present(values).drop_duplicates().head(3)
    if kind == "Decimal":
        present = pd.to_numeric(present).round(2).astype(str)
    return ", ".join(v if len(v) <= 16 else v[:15] + "…" for v in present)


def profile(frame: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    rows = []
    for column in frame.columns:
        kind = infer_type(frame[column])
        rows.append({"Column": column, "Example values": _examples(frame[column], kind),
                     "Type": kind, "Role": "Ignore", "Unit": ""})
    table = pd.DataFrame(rows)
    time_label = _suggest_roles(table, frame)
    return table, time_label


def _suggest_roles(table: pd.DataFrame, frame: pd.DataFrame) -> str:
    def first(mask):
        hits = table.index[mask & (table["Role"] == "Ignore")]
        return hits[0] if len(hits) else None

    participant = first(table["Column"].str.contains(_ID_NAME) & table["Type"].isin(["Text", "Integer"]))
    if participant is not None:
        table.loc[participant, "Role"] = "Participant ID"

    time_row = first(table["Type"].isin(["Date", "Date and time"]))
    if time_row is None:
        time_row = first(table["Column"].str.contains(_TIME_NAME) & (table["Type"] == "Integer"))
    time_label = "Date"
    if time_row is not None:
        table.loc[time_row, "Role"] = "Time"
        time_label = {"Date": "Date", "Date and time": "Date and time"}.get(table.loc[time_row, "Type"], "Day number")

    for index, row in table.iterrows():
        if row["Role"] != "Ignore":
            continue
        if row["Type"] in ("Integer", "Decimal"):
            table.loc[index, "Role"] = "Measurement"
        elif row["Type"] == "Text" and frame[row["Column"]].nunique(dropna=True) <= 20:
            table.loc[index, "Role"] = "Participant attribute"
    return time_label


def validate_mapping(mapping: pd.DataFrame, time_label: str) -> list[str]:
    errors = [] if time_label in TIME_KINDS else ["Choose a time axis."]
    roles = mapping["Role"].value_counts()
    if roles.get("Participant ID", 0) != 1:
        errors.append("Choose exactly one column as Participant ID.")
    if roles.get("Time", 0) != 1:
        errors.append("Choose exactly one column as Time.")
    if roles.get("Measurement", 0) < 1:
        errors.append("Choose at least one Measurement column.")
    time_rows = mapping[mapping["Role"] == "Time"]
    if len(time_rows) == 1:
        kind = time_rows.iloc[0]["Type"]
        if time_label == "Day number" and kind not in ("Integer", "Decimal"):
            errors.append("A day number time axis needs a numeric Time column.")
        if time_label != "Day number" and kind not in ("Date", "Date and time"):
            errors.append("This Time column does not contain dates. Pick Day number or another column.")
    return errors


def slug_for(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "dataset"
    slug, n = base, 2
    while slug == LIFESNAPS_SLUG or (DATASETS_DIR / slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def safe_filename(filename: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name).lstrip(".")
    return name if name.lower().endswith(".csv") else (name or "upload") + ".csv"


def _raw_path(folder: Path, filename: str) -> Path:
    raw = (folder / "raw").resolve()
    target = (raw / safe_filename(filename)).resolve()
    if not target.is_relative_to(raw):
        raise ValueError("Invalid file name.")
    return target


def import_dataset(frame: pd.DataFrame, raw_bytes: bytes, filename: str, name: str, source: str,
                   mapping: pd.DataFrame, time_label: str, progress=None) -> dict:
    slug = slug_for(name)
    folder = DATASETS_DIR / slug
    filename = safe_filename(filename)
    (folder / "raw").mkdir(parents=True, exist_ok=True)
    _raw_path(folder, filename).write_bytes(raw_bytes)
    meta = {
        "slug": slug, "name": name.strip(), "source": source.strip(),
        "description": f"Imported from {filename}", "source_file": filename,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "time_label": time_label, "time_kind": TIME_KINDS[time_label],
        "mapping": [{"column": r["Column"], "role": r["Role"], "unit": (r["Unit"] or "").strip(),
                     "type": r["Type"]} for r in mapping.to_dict("records")],
    }
    return run_pipeline(folder, meta, frame, progress)


def rerun(folder: Path, progress=None) -> dict:
    meta = json.loads((folder / "dataset.json").read_text(encoding="utf-8"))
    frame = read_csv(_raw_path(folder, meta["source_file"]))
    return run_pipeline(folder, meta, frame, progress)


def run_pipeline(folder: Path, meta: dict, frame: pd.DataFrame, progress=None) -> dict:
    report = progress or (lambda stage, detail: None)
    started = time.perf_counter()
    roles = {m["column"]: m for m in meta["mapping"]}
    pcol = next(c for c, m in roles.items() if m["role"] == "Participant ID")
    tcol = next(c for c, m in roles.items() if m["role"] == "Time")
    measures = [c for c, m in roles.items() if m["role"] == "Measurement"]
    attributes = [c for c, m in roles.items() if m["role"] == "Participant attribute"]
    units = {c: m.get("unit", "") for c, m in roles.items()}
    stages = []

    report("Raw files", f"{len(frame):,} rows read from {meta['source_file']}")
    stages.append({"name": "Raw files", "role": "Original CSV, untouched",
                   "counts": [["Rows", len(frame)], ["Columns", frame.shape[1]]]})

    report("Bronze", "Writing a Parquet copy with load metadata")
    bronze = frame.copy()
    bronze["_source_file"] = meta["source_file"]
    bronze["_source_row"] = np.arange(1, len(bronze) + 1)
    bronze["_ingestion_timestamp"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    bronze.to_parquet(folder / "bronze.parquet", index=False)
    stages.append({"name": "Bronze", "role": "Parquet copy with source file, row number and load time",
                   "counts": [["Rows", len(bronze)]]})

    report("Silver", "Checking types, time values and duplicates")
    silver, checks = _silver(bronze, pcol, tcol, meta["time_kind"], measures, attributes)
    silver.to_parquet(folder / "silver.parquet", index=False)
    note = None
    if checks["exact_duplicates_removed"] or checks["conflicting_rows"]:
        note = (f"{checks['exact_duplicates_removed']:,} duplicates removed, "
                f"{checks['conflicting_rows']:,} conflicting rows flagged")
    stages.append({"name": "Silver", "role": "Types, time values and duplicates checked",
                   "counts": [["Rows", len(silver)], ["Flagged", int((silver["quality_flag"] != "valid").sum())]],
                   "note": note})

    report("Gold", "Keeping usable rows for analysis")
    gold = _gold(silver, attributes, measures)
    gold.to_parquet(folder / "gold.parquet", index=False)
    stages.append({"name": "Gold", "role": "Analysis table used by the app",
                   "counts": [["Rows", len(gold)], ["Participants", gold["participant"].nunique()]]})

    report("Knowledge graph", "Writing RDF triples")
    graph = write_ntriples(folder / "graph.nt", meta, gold, measures, attributes, units)
    stages.append({"name": "Knowledge graph", "role": "RDF with SOSA and PROV-O",
                   "counts": [["Triples", graph["triples"]], ["Observations", graph["observations"]]]})

    meta["graph"] = graph
    meta["last_run"] = {
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "duration_s": round(time.perf_counter() - started, 1),
        "stages": stages, "checks": checks,
    }
    (folder / "dataset.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def _parse_time(raw: pd.Series, kind: str) -> pd.Series:
    text = raw.astype("string").str.strip()
    if kind == "day":
        days = pd.to_numeric(text, errors="coerce")
        return days.astype("Int64") if (days.dropna() % 1 == 0).all() else days
    parsed = pd.to_datetime(text, errors="coerce", format="mixed")
    return parsed.dt.normalize() if kind == "date" else parsed


def _silver(bronze, pcol, tcol, time_kind, measures, attributes):
    silver = pd.DataFrame({"participant": bronze[pcol].astype("string").str.strip()})
    silver["time"] = _parse_time(bronze[tcol], time_kind)
    for column in attributes:
        silver[column] = bronze[column].astype("string").str.strip()
    invalid_numbers = 0
    for column in measures:
        text = bronze[column].astype("string").str.strip()
        numbers = pd.to_numeric(text, errors="coerce")
        invalid_numbers += int((text.notna() & (text != "") & numbers.isna()).sum())
        silver[column] = numbers
    silver["_source_row"] = bronze["_source_row"].to_numpy()

    flag = pd.Series("valid", index=silver.index, dtype="object")
    flag[silver["time"].isna()] = "invalid_time"
    flag[silver["participant"].isna() | (silver["participant"] == "")] = "missing_participant"
    silver["quality_flag"] = flag

    values = ["participant", "time", *attributes, *measures]
    exact = silver.duplicated(subset=values, keep="first") & (silver["quality_flag"] == "valid")
    silver = silver[~exact].copy()
    valid = silver["quality_flag"] == "valid"
    conflicting = silver.duplicated(subset=["participant", "time"], keep=False) & valid
    silver.loc[conflicting, "quality_flag"] = "conflicting_duplicate"

    checks = {
        "exact_duplicates_removed": int(exact.sum()),
        "conflicting_rows": int(conflicting.sum()),
        "invalid_time": int((silver["quality_flag"] == "invalid_time").sum()),
        "missing_participant": int((silver["quality_flag"] == "missing_participant").sum()),
        "invalid_numbers": invalid_numbers,
        "missing_cells": int(silver[measures].isna().sum().sum()),
    }
    return silver.reset_index(drop=True), checks


def _gold(silver, attributes, measures):
    kept = silver[silver["quality_flag"].isin(KEPT_FLAGS)]
    gold = kept[["participant", "time", *attributes, *measures, "quality_flag", "_source_row"]].copy()
    gold["measurement_count"] = gold[measures].notna().sum(axis=1)
    return gold.sort_values(["participant", "time", "_source_row"]).reset_index(drop=True)


def _iri(value: str) -> str:
    return f"<{value}>"


def _lit(value, datatype: str | None = None) -> str:
    text = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
    return f'"{text}"' + (f"^^<{XSD}{datatype}>" if datatype else "")


def _q(value) -> str:
    return quote(str(value), safe="")


def _time_text(value, kind: str) -> str:
    if kind == "day":
        return str(value)
    return value.strftime("%Y-%m-%d") if kind == "date" else value.isoformat()


def graph_base(slug: str) -> str:
    return f"{DATA}{slug}/"


def write_ntriples(path: Path, meta: dict, gold: pd.DataFrame, measures, attributes, units) -> dict:
    with path.open("w", encoding="utf-8", newline="\n") as out:
        counts = emit_ntriples(out, meta, gold, measures, attributes, units)
    return {"file": path.name, **counts}


def mapping_columns(meta: dict) -> tuple[list[str], list[str], dict]:
    roles = meta["mapping"]
    measures = [m["column"] for m in roles if m["role"] == "Measurement"]
    attributes = [m["column"] for m in roles if m["role"] == "Participant attribute"]
    units = {m["column"]: m.get("unit", "") for m in roles}
    return measures, attributes, units


def sample_ntriples(meta: dict, gold: pd.DataFrame, participants: list[str]) -> str:
    measures, attributes, units = mapping_columns(meta)
    buffer = io.StringIO()
    emit_ntriples(buffer, meta, gold[gold["participant"].isin(participants)], measures, attributes, units)
    return buffer.getvalue()


def _time_predicate(kind: str, gold: pd.DataFrame) -> tuple[str, str]:
    return {
        "date": (SOSA + "resultTime", "date"),
        "datetime": (SOSA + "resultTime", "dateTime"),
        "day": (NOES + "studyDay", "integer" if str(gold["time"].dtype) == "Int64" else "decimal"),
    }[kind]


def emit_ntriples(out, meta: dict, gold: pd.DataFrame, measures, attributes, units) -> dict:
    base = graph_base(meta["slug"])
    kind = meta["time_kind"]
    time_pred, time_type = _time_predicate(kind, gold)
    dataset = _iri(base + "dataset")
    written = [0, 0]

    def triple(s, p, o):
        out.write(f"{s} {p} {o} .\n")
        written[0] += 1

    triple(dataset, RDF_TYPE, _iri(NOES + "Dataset"))
    triple(dataset, RDF_TYPE, _iri(PROV + "Entity"))
    triple(dataset, RDFS_LABEL, _lit(meta["name"]))
    if meta.get("source"):
        triple(dataset, _iri(DCT + "source"), _lit(meta["source"]))
    source_file = _iri(base + "source-file")
    triple(source_file, RDFS_LABEL, _lit(meta["source_file"]))
    triple(dataset, _iri(PROV + "wasDerivedFrom"), source_file)

    properties = {}
    for column in measures:
        prop = _iri(base + "property/" + _q(column))
        properties[column] = prop
        triple(prop, RDF_TYPE, _iri(SOSA + "ObservableProperty"))
        triple(prop, RDFS_LABEL, _lit(column))
        if units.get(column):
            triple(prop, _iri(NOES + "unitLabel"), _lit(units[column]))
    attribute_props = {a: _iri(base + "attribute/" + _q(a)) for a in attributes}
    for column, prop in attribute_props.items():
        triple(prop, RDFS_LABEL, _lit(column))

    for pid, rows in gold.groupby("participant", sort=True):
        node = _iri(base + "participant/" + _q(pid))
        triple(node, RDF_TYPE, _iri(NOES + "Participant"))
        triple(node, _iri(NOES + "participantId"), _lit(pid))
        triple(node, _iri(NOES + "belongsToDataset"), dataset)
        for column, prop in attribute_props.items():
            values = rows[column].dropna()
            if not values.empty:
                triple(node, prop, _lit(values.iloc[0]))

        columns = [rows["time"], rows["_source_row"], *(rows[m] for m in measures)]
        for time_value, source_row, *values in zip(*columns):
            stamp = _time_text(time_value, kind)
            record = _iri(f"{base}record/{_q(pid)}/{_q(stamp)}")
            triple(record, RDF_TYPE, _iri(SOSA + "ObservationCollection"))
            triple(record, _iri(SOSA + "hasFeatureOfInterest"), node)
            triple(record, _iri(time_pred), _lit(stamp, time_type))
            triple(record, _iri(PROV + "wasDerivedFrom"), dataset)
            triple(record, _iri(NOES + "sourceRow"), _lit(int(source_row), "integer"))
            for column, value in zip(measures, values):
                if pd.isna(value):
                    continue
                obs = _iri(f"{base}obs/{_q(pid)}/{_q(stamp)}/{_q(column)}")
                triple(record, _iri(SOSA + "hasMember"), obs)
                triple(obs, _iri(SOSA + "observedProperty"), properties[column])
                triple(obs, _iri(SOSA + "hasSimpleResult"),
                       _lit(np.format_float_positional(float(value), trim="-"), "decimal"))
                written[1] += 1
    return {"triples": written[0], "participants": int(gold["participant"].nunique()),
            "records": len(gold), "observations": written[1]}
