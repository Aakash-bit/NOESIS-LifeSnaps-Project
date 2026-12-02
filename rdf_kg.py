
from __future__ import annotations

import math
import json
import os
import tempfile
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

import pandas as pd
from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, PROV, DCTERMS

ROOT = Path(__file__).resolve().parent
ONTOLOGY_FILE = ROOT / "ontology" / "core" / "NOESIS.rdf"
KG_DIR = ROOT / "knowledge_graph"
ONTOLOGY_TTL = KG_DIR / "ontology.ttl"
DATA_TTL = KG_DIR / "data.ttl"  # legacy Turtle cache; retained for compatibility
DATA_NT = KG_DIR / "data.nt"    # faster N-Triples cache for the full graph
CACHE_META = KG_DIR / "cache_metadata.json"
QUERY_DIR = KG_DIR / "queries"

NOES = Namespace("http://noesis-project.org/ontology#")
DATA = Namespace("http://noesis-project.org/data/")
TIME = Namespace("http://www.w3.org/2006/time#")
QUDT = Namespace("http://qudt.org/schema/qudt/")
UNIT = Namespace("http://qudt.org/vocab/unit/")
SH = Namespace("http://www.w3.org/ns/shacl#")

DATASET_GOLD = "lifesnaps-gold"
DATASET_DEMO = "noesis-streamlit-demo"
GRAPH_BUILD_VERSION = "full-lifesnaps-v1"

PREFIXES = f"""
PREFIX noes: <{NOES}>
PREFIX data: <{DATA}>
PREFIX rdf: <{RDF}>
PREFIX rdfs: <{RDFS}>
PREFIX xsd: <{XSD}>
PREFIX time: <{TIME}>
PREFIX prov: <{PROV}>
PREFIX qudt: <{QUDT}>
"""


# --------------------------------------------------------------------------- #
# Ontology: existing OWL file + small extensions needed by the data
# --------------------------------------------------------------------------- #
# NOESIS.rdf does not yet define everything LifeSnaps contains (hour, stress,
# temperature, detailed sleep...). These terms are added here, in the same
# namespace, so the Protege file stays untouched. Copy them into Protege if you
# want everything in a single file.
_EXT_CLASSES = {
    "RestingHeartRateMeasurement": NOES.HeartRateMeasurement,
    "StressMeasurement": NOES.ActivityMeasurement,
    "TemperatureMeasurement": NOES.Measurement,
}
_EXT_DATA_PROPS = {
    "hourOfDay": (NOES.HourlyActivity, XSD.integer),
    "minutesAsleep": (NOES.SleepRecord, XSD.decimal),
    "minutesAwake": (NOES.SleepRecord, XSD.decimal),
    "sleepEfficiency": (NOES.SleepRecord, XSD.decimal),
    "stressScore": (NOES.StressMeasurement, XSD.decimal),
    "temperatureValue": (NOES.TemperatureMeasurement, XSD.decimal),
}


def load_ontology() -> Graph:
    g = Graph()
    g.parse(ONTOLOGY_FILE, format="xml")  # owl:imports are not downloaded
    for name, parent in _EXT_CLASSES.items():
        g.add((NOES[name], RDF.type, OWL.Class))
        g.add((NOES[name], RDFS.subClassOf, parent))
    for name, (domain, rng) in _EXT_DATA_PROPS.items():
        g.add((NOES[name], RDF.type, OWL.DatatypeProperty))
        g.add((NOES[name], RDFS.domain, domain))
        g.add((NOES[name], RDFS.range, rng))
    # OWL imports (QUDT, PROV, SSN) are not resolved offline:
    # declare locally what the queries need.
    g.add((NOES.Activity, RDFS.label, Literal("Activity", lang="en")))
    g.add((NOES.GraphBuildMetadata, RDF.type, OWL.Class))
    return g


def bind_prefixes(g: Graph) -> Graph:
    g.bind("noes", NOES)
    g.bind("data", DATA)
    g.bind("time", TIME)
    g.bind("qudt", QUDT)
    g.bind("unit", UNIT)
    g.bind("prov", PROV)
    g.bind("dct", DCTERMS)
    return g


def new_graph() -> Graph:
    g = bind_prefixes(load_ontology())
    _add_provenance_skeleton(g)
    return g


def _add_provenance_skeleton(g: Graph) -> None:
    """Datasets + Bronze -> Silver -> Gold processing chain (provenance)."""
    steps = {}
    for name in ("bronze", "silver", "gold"):
        a = DATA[f"process/{name}"]
        g.add((a, RDF.type, NOES.DataProcessingActivity))
        g.add((a, RDFS.label, Literal(f"{name.capitalize()} layer processing")))
        steps[name] = a
    g.add((steps["silver"], PROV.wasInformedBy, steps["bronze"]))
    g.add((steps["gold"], PROV.wasInformedBy, steps["silver"]))
    for key, label in ((DATASET_GOLD, "LifeSnaps Gold (historical)"),
                       (DATASET_DEMO, "NOESIS Streamlit demo (synthetic)")):
        d = DATA[f"dataset/{key}"]
        g.add((d, RDF.type, NOES.Dataset))
        g.add((d, RDFS.label, Literal(label)))
        g.add((d, NOES.wasProcessedBy, steps["gold"]))


# --------------------------------------------------------------------------- #
# Deterministic URIs = the anti-duplicate key
# --------------------------------------------------------------------------- #
def _q(value) -> str:
    return quote(str(value).strip(), safe="")


def _date_str(value) -> str:
    return pd.to_datetime(value).strftime("%Y-%m-%d")


def participant_uri(pid) -> URIRef:
    return DATA[f"participant/{_q(pid)}"]


def date_uri(date_value) -> URIRef:
    return DATA[f"date/{_date_str(date_value)}"]


def daily_uri(pid, date_value) -> URIRef:
    return DATA[f"daily/{_q(pid)}/{_date_str(date_value)}"]


def hourly_uri(pid, date_value, hour) -> URIRef:
    return DATA[f"hourly/{_q(pid)}/{_date_str(date_value)}/{int(hour):02d}"]


# --------------------------------------------------------------------------- #
# Populating the graph
# --------------------------------------------------------------------------- #
def _num(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _dec(value) -> Literal:
    return Literal(Decimal(str(round(value, 4))), datatype=XSD.decimal)


def _int(value) -> Literal:
    return Literal(int(round(value)), datatype=XSD.integer)


def _add_measurement(g, act, suffix, cls, props, quality, mode, unit=None):
    """props = [(predicate, Literal), ...]. Creates nothing if there is no value."""
    if not props:
        return
    m = URIRef(f"{act}/{suffix}")
    if mode == "upsert":
        g.remove((m, None, None))
    g.add((m, RDF.type, cls))
    g.add((act, NOES.hasMeasurement, m))
    if unit is not None:
        g.add((m, QUDT.hasUnit, unit))
    if quality:
        g.add((m, NOES.qualityStatus, Literal(str(quality))))
    for pred, lit in props:
        g.add((m, pred, lit))


def _add_activity_core(g, act, cls, pid, date_value, dataset, rec, mode):
    p = participant_uri(pid)
    d = date_uri(date_value)
    g.add((p, RDF.type, NOES.Participant))
    g.add((p, NOES.participantId, Literal(str(pid).strip(), datatype=XSD.string)))
    g.add((d, RDF.type, NOES.TimeRecord))
    g.add((d, TIME.inXSDDate, Literal(_date_str(date_value), datatype=XSD.date)))
    g.add((act, RDF.type, cls))
    g.add((act, NOES.recordedAt, d))
    g.add((act, NOES.belongsToDataset, DATA[f"dataset/{dataset}"]))
    mc = _num(rec.get("measurement_count"))
    if mc is not None:
        if mode == "upsert":
            g.remove((act, NOES.measurementCount, None))
        g.add((act, NOES.measurementCount, _int(mc)))
    return p


def add_daily(g: Graph, rec: dict, dataset: str = DATASET_GOLD, mode: str = "upsert") -> URIRef:
    """mode='upsert': replaces existing values for the same key.
    mode='append': adds without replacing (used to demonstrate a SHACL conflict)."""
    pid, dt = rec["id"], rec["date"]
    act = daily_uri(pid, dt)
    p = _add_activity_core(g, act, NOES.DailyActivity, pid, dt, dataset, rec, mode)
    g.add((p, NOES.hasDailyActivity, act))
    q = rec.get("quality_flag")

    v = _num(rec.get("steps"))
    _add_measurement(g, act, "steps", NOES.StepCount,
                     [(NOES.stepCount, _int(v))] if v is not None else [], q, mode, UNIT.NUM)
    v = _num(rec.get("calories"))
    _add_measurement(g, act, "calories", NOES.CalorieMeasurement,
                     [(NOES.calorieValue, _dec(v))] if v is not None else [], q, mode, UNIT.KiloCAL)
    v = _num(rec.get("distance"))
    _add_measurement(g, act, "distance", NOES.DistanceMeasurement,
                     [(NOES.distanceValue, _dec(v))] if v is not None else [], q, mode)
    v = _num(rec.get("resting_hr"))
    _add_measurement(g, act, "resting_hr", NOES.RestingHeartRateMeasurement,
                     [(NOES.heartRateValue, _dec(v))] if v is not None else [], q, mode,
                     UNIT["BEAT-PER-MIN"])
    sleep = []
    for key, pred in (("sleep_duration", NOES.sleepDuration), ("minutesAsleep", NOES.minutesAsleep),
                      ("minutesAwake", NOES.minutesAwake), ("sleep_efficiency", NOES.sleepEfficiency)):
        v = _num(rec.get(key))
        if v is not None:
            sleep.append((pred, _dec(v)))
    _add_measurement(g, act, "sleep", NOES.SleepRecord, sleep, q, mode)
    v = _num(rec.get("stress_score"))
    _add_measurement(g, act, "stress", NOES.StressMeasurement,
                     [(NOES.stressScore, _dec(v))] if v is not None else [], q, mode)
    return act


def add_hourly(g: Graph, rec: dict, dataset: str = DATASET_GOLD, mode: str = "upsert") -> URIRef:
    pid, dt, hour = rec["id"], rec["date"], int(rec["hour"])
    act = hourly_uri(pid, dt, hour)
    p = _add_activity_core(g, act, NOES.HourlyActivity, pid, dt, dataset, rec, mode)
    g.add((p, NOES.hasHourlyActivity, act))
    if mode == "upsert":
        g.remove((act, NOES.hourOfDay, None))
    g.add((act, NOES.hourOfDay, Literal(hour, datatype=XSD.integer)))
    q = rec.get("quality_flag")

    v = _num(rec.get("steps"))
    _add_measurement(g, act, "steps", NOES.StepCount,
                     [(NOES.stepCount, _int(v))] if v is not None else [], q, mode, UNIT.NUM)
    v = _num(rec.get("calories"))
    _add_measurement(g, act, "calories", NOES.CalorieMeasurement,
                     [(NOES.calorieValue, _dec(v))] if v is not None else [], q, mode, UNIT.KiloCAL)
    v = _num(rec.get("distance"))
    _add_measurement(g, act, "distance", NOES.DistanceMeasurement,
                     [(NOES.distanceValue, _dec(v))] if v is not None else [], q, mode)
    v = _num(rec.get("bpm"))
    _add_measurement(g, act, "bpm", NOES.HeartRateMeasurement,
                     [(NOES.heartRateValue, _dec(v))] if v is not None else [], q, mode,
                     UNIT["BEAT-PER-MIN"])
    v = _num(rec.get("temperature"))
    _add_measurement(g, act, "temperature", NOES.TemperatureMeasurement,
                     [(NOES.temperatureValue, _dec(v))] if v is not None else [], q, mode,
                     UNIT.DEG_C)
    return act


def _iter_frame_records(frame: pd.DataFrame):
    """Yield row dictionaries without materializing the entire frame as records."""
    if frame is None or frame.empty:
        return
    columns = list(frame.columns)
    for values in frame.itertuples(index=False, name=None):
        yield dict(zip(columns, values))


def load_dataframes(
    g: Graph,
    daily: pd.DataFrame | None,
    hourly: pd.DataFrame | None,
    dataset: str = DATASET_GOLD,
    progress_callback=None,
    batch_size: int = 1000,
) -> None:
    """Load every source row efficiently into a fresh graph.

    A fresh graph has no previous values to replace, so append mode avoids
    expensive wildcard removals for every measurement. Deterministic URIs keep
    duplicate source keys from creating duplicate RDF resources.
    """
    daily_total = 0 if daily is None else len(daily)
    hourly_total = 0 if hourly is None else len(hourly)
    total = daily_total + hourly_total
    done = 0

    for label, frame, add_fn in (
        ("daily", daily, add_daily),
        ("hourly", hourly, add_hourly),
    ):
        if frame is None or frame.empty:
            continue
        for rec in _iter_frame_records(frame):
            # Fresh graph: append avoids Graph.remove scans for every measure.
            add_fn(g, rec, dataset, mode="append")
            done += 1
            if progress_callback and (done % batch_size == 0 or done == total):
                progress_callback(
                    done / max(total, 1),
                    f"Building RDF graph: {label} records {done:,}/{total:,}",
                )

    if progress_callback:
        progress_callback(1.0, "RDF triples created; preparing cache…")


def build_sample_graph(daily_df: pd.DataFrame, hourly_df: pd.DataFrame,
                       n_participants: int = 5, hourly_days: int = 3) -> Graph:
    """Demo graph: a few participants that have real data
    (the full graph = ~7,400 days + 159,000 hours, too heavy for a demo)."""
    g = new_graph()
    has_values = daily_df.dropna(subset=["steps"])
    ids = list(has_values["id"].astype(str).value_counts().index[:n_participants])
    d = daily_df[daily_df["id"].astype(str).isin(ids)]
    h = hourly_df[hourly_df["id"].astype(str).isin(ids)].copy()
    h["date"] = pd.to_datetime(h["date"])
    keep = []
    for _, sub in h.groupby(h["id"].astype(str)):
        days = sorted(sub["date"].dt.normalize().unique())[:hourly_days]
        keep.append(sub[sub["date"].dt.normalize().isin(days)])
    h = pd.concat(keep) if keep else h.iloc[0:0]
    load_dataframes(g, d, h, DATASET_GOLD)
    return g


def build_full_graph(
    daily_df: pd.DataFrame,
    hourly_df: pd.DataFrame,
    progress_callback=None,
) -> Graph:
    """Build the complete LifeSnaps graph from every daily and hourly Gold row.

    Deterministic participant/activity URIs preserve de-duplication. No participant
    or date sampling is applied.
    """
    g = new_graph()
    load_dataframes(
        g, daily_df, hourly_df, DATASET_GOLD,
        progress_callback=progress_callback,
    )
    g.add((
        DATA["metadata/graph-build-version"],
        RDF.type,
        NOES.GraphBuildMetadata,
    ))
    g.add((
        DATA["metadata/graph-build-version"],
        RDFS.label,
        Literal(GRAPH_BUILD_VERSION),
    ))
    return g


def _expected_activity_counts(daily_df: pd.DataFrame, hourly_df: pd.DataFrame) -> tuple[int, int, int]:
    """Count unique activity keys and participants without creating row dictionaries."""
    daily_keys = set()
    hourly_keys = set()
    participant_ids = set()

    if daily_df is not None and not daily_df.empty:
        for pid, dt in daily_df[["id", "date"]].itertuples(index=False, name=None):
            pid = str(pid).strip()
            participant_ids.add(pid)
            daily_keys.add((pid, _date_str(dt)))

    if hourly_df is not None and not hourly_df.empty:
        for pid, dt, hour in hourly_df[["id", "date", "hour"]].itertuples(index=False, name=None):
            pid = str(pid).strip()
            participant_ids.add(pid)
            hourly_keys.add((pid, _date_str(dt), int(hour)))

    return len(daily_keys), len(hourly_keys), len(participant_ids)


def _graph_activity_counts(g: Graph) -> tuple[int, int, int]:
    return (
        len(set(g.subjects(RDF.type, NOES.DailyActivity))),
        len(set(g.subjects(RDF.type, NOES.HourlyActivity))),
        len(set(g.subjects(RDF.type, NOES.Participant))),
    )


def _cache_signature(daily_df, hourly_df) -> dict:
    daily_count, hourly_count, participant_count = _expected_activity_counts(
        daily_df, hourly_df
    )
    return {
        "build_version": GRAPH_BUILD_VERSION,
        "daily_activities": daily_count,
        "hourly_activities": hourly_count,
        "participants": participant_count,
    }


def _read_cache_metadata() -> dict | None:
    if not CACHE_META.exists():
        return None
    try:
        with CACHE_META.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _write_cache_metadata(metadata: dict) -> None:
    KG_DIR.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_META.with_suffix(".json.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)
    os.replace(temporary, CACHE_META)


def _parse_data_cache() -> Graph | None:
    """Load the fast N-Triples cache, falling back to the previous Turtle cache."""
    candidates = []
    if DATA_NT.exists() and DATA_NT.stat().st_size:
        candidates.append((DATA_NT, "nt"))
    if DATA_TTL.exists() and DATA_TTL.stat().st_size:
        candidates.append((DATA_TTL, "turtle"))

    for path, fmt in candidates:
        try:
            graph = bind_prefixes(Graph())
            graph.parse(path, format=fmt)
            return graph
        except Exception:
            continue
    return None


def load_or_build(daily_df, hourly_df, progress_callback=None) -> Graph:
    """Load a validated cache or build the complete LifeSnaps graph.

    Metadata is checked before parsing the large graph, avoiding a full 200+ MB
    Turtle parse merely to discover that the cache belongs to an older build.
    """
    expected = _cache_signature(daily_df, hourly_df)
    metadata = _read_cache_metadata()

    expected_counts = (
        expected["daily_activities"],
        expected["hourly_activities"],
        expected["participants"],
    )

    # Fast path: compare only the expected signature fields.
    # Ignore additional metadata such as cache_file and cache_size_bytes.
    metadata_matches = (
            metadata is not None
            and all(metadata.get(key) == value for key, value in expected.items())
    )

    cache_path = DATA_NT if DATA_NT.exists() and DATA_NT.stat().st_size else DATA_TTL

    if cache_path.exists() and cache_path.stat().st_size and metadata_matches:
        if progress_callback:
            progress_callback(0.05, "Matching RDF cache found; loading graph…")
        cached = _parse_data_cache()
        if cached is not None and _graph_activity_counts(cached) == expected_counts:
            cached += load_ontology()
            _add_provenance_skeleton(cached)
            if progress_callback:
                progress_callback(1.0, f"RDF cache loaded: {len(cached):,} triples")
            return bind_prefixes(cached)

    # One-time migration path for the already-created large Turtle cache.
    # If it is the expected full graph, convert it to N-Triples instead of rebuilding.
    if metadata is None and DATA_TTL.exists() and DATA_TTL.stat().st_size:
        if progress_callback:
            progress_callback(0.02, "Checking existing Turtle cache for one-time migration…")
        legacy = bind_prefixes(Graph())
        try:
            legacy.parse(DATA_TTL, format="turtle")
            marker = legacy.value(DATA["metadata/graph-build-version"], RDFS.label)
            if marker is not None and str(marker) == GRAPH_BUILD_VERSION:
                if _graph_activity_counts(legacy) == expected_counts:
                    legacy += load_ontology()
                    _add_provenance_skeleton(legacy)
                    save_graph(legacy, metadata=expected, progress_callback=progress_callback)
                    if progress_callback:
                        progress_callback(1.0, f"Existing RDF cache migrated: {len(legacy):,} triples")
                    return bind_prefixes(legacy)
        except Exception:
            # Invalid/partial legacy cache: rebuild from source below.
            pass

    if progress_callback:
        progress_callback(0.0, "Building complete LifeSnaps RDF graph…")
    full_graph = build_full_graph(
        daily_df, hourly_df, progress_callback=progress_callback
    )
    save_graph(full_graph, metadata=expected, progress_callback=progress_callback)
    if progress_callback:
        progress_callback(1.0, f"RDF graph ready: {len(full_graph):,} triples")
    return full_graph


def save_graph(g: Graph, metadata: dict | None = None, progress_callback=None) -> None:
    """Atomically save the graph in N-Triples; also persist the small ontology TTL.

    N-Triples avoids Turtle's expensive prefix/pretty-print processing on the large
    LifeSnaps graph. A temporary file is renamed only after serialization succeeds.
    """
    KG_DIR.mkdir(parents=True, exist_ok=True)

    ontology = bind_prefixes(load_ontology())
    ontology_tmp = ONTOLOGY_TTL.with_suffix(".ttl.tmp")
    ontology.serialize(destination=str(ontology_tmp), format="turtle")
    os.replace(ontology_tmp, ONTOLOGY_TTL)

    fd, temp_name = tempfile.mkstemp(
        prefix="data_", suffix=".nt.tmp", dir=str(KG_DIR)
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        if progress_callback:
            progress_callback(0.0, "Writing RDF cache in fast N-Triples format…")
        bind_prefixes(g).serialize(destination=str(temp_path), format="nt")
        os.replace(temp_path, DATA_NT)
    finally:
        if temp_path.exists():
            temp_path.unlink()

    if metadata is None:
        daily_count, hourly_count, participant_count = _graph_activity_counts(g)
        metadata = {
            "build_version": GRAPH_BUILD_VERSION,
            "daily_activities": daily_count,
            "hourly_activities": hourly_count,
            "participants": participant_count,
        }
    metadata = dict(metadata)
    metadata["cache_format"] = "nt"
    metadata["cache_file"] = DATA_NT.name
    metadata["cache_size_bytes"] = DATA_NT.stat().st_size
    _write_cache_metadata(metadata)

    if progress_callback:
        progress_callback(1.0, f"RDF cache saved: {DATA_NT.stat().st_size / (1024**2):.1f} MB")


_SHARED_GRAPH: Graph | None = None


def shared_graph(daily_df=None, hourly_df=None, progress_callback=None) -> Graph:
    """Process-wide shared graph (used when syncing from the form)."""
    global _SHARED_GRAPH
    if _SHARED_GRAPH is None:
        if daily_df is None:
            g = bind_prefixes(Graph())
            loaded = _parse_data_cache()
            if loaded is not None:
                g = loaded
            _SHARED_GRAPH = g
        else:
            _SHARED_GRAPH = load_or_build(
                daily_df, hourly_df, progress_callback=progress_callback
            )
    # Make sure the ontology is present (subclasses, domains, etc.)
    if (NOES.StepCount, RDFS.subClassOf, NOES.ActivityMeasurement) not in _SHARED_GRAPH:
        _SHARED_GRAPH += load_ontology()
        _add_provenance_skeleton(_SHARED_GRAPH)
    return _SHARED_GRAPH


def sync_record(record: dict, granularity: str, g: Graph | None = None) -> str:
    g = g if g is not None else shared_graph()
    before = len(g)
    if granularity == "daily":
        add_daily(g, record, DATASET_DEMO, "upsert")
    elif granularity == "hourly":
        add_hourly(g, record, DATASET_DEMO, "upsert")
    else:
        raise ValueError("granularity must be 'daily' or 'hourly'")
    save_graph(g)
    delta = len(g) - before
    return (f"Added to the RDF knowledge graph ({granularity}, participant {record['id']}): "
            f"{delta:+d} triples" + (" - already present, nothing duplicated." if delta == 0 else "."))


def delete_record(granularity: str, pid: str, date_value: str, hour: int | None = None,
                  g: Graph | None = None) -> int:
    """Deletes only an observation that belongs to the demo dataset."""
    g = g if g is not None else shared_graph()
    act = daily_uri(pid, date_value) if granularity == "daily" else hourly_uri(pid, date_value, hour)
    if (act, NOES.belongsToDataset, DATA[f"dataset/{DATASET_DEMO}"]) not in g:
        return 0
    for m in list(g.objects(act, NOES.hasMeasurement)):
        g.remove((m, None, None))
    g.remove((act, None, None))
    g.remove((None, None, act))
    save_graph(g)
    return 1


# --------------------------------------------------------------------------- #
# SPARQL
# --------------------------------------------------------------------------- #
def _cell(term):
    if term is None:
        return None
    if isinstance(term, URIRef):
        return _short(term).replace(str(RDFS), "rdfs:").replace(str(RDF), "rdf:")
    v = term.toPython()
    return float(v) if isinstance(v, Decimal) else (str(v) if hasattr(v, "isoformat") else v)


def sparql(g: Graph, query: str) -> pd.DataFrame:
    res = g.query(PREFIXES + query)
    return pd.DataFrame([[_cell(x) for x in row] for row in res],
                        columns=[str(v) for v in res.vars])


PRESET_QUERIES: dict[str, tuple[str, str]] = {
    "1. Reasoning: instances per class (subclasses included)": (
        "A step measurement is also an ActivityMeasurement and a Measurement: "
        "the ontology (rdfs:subClassOf) says so, not the code.",
        """SELECT ?class_name (COUNT(DISTINCT ?x) AS ?instances) WHERE {
  ?x rdf:type/rdfs:subClassOf* ?class_name .
  FILTER(STRSTARTS(STR(?class_name), STR(noes:)))
} GROUP BY ?class_name ORDER BY DESC(?instances)""",
    ),
    "2. All heart-rate measurements (resting + hourly)": (
        "A single query on noes:HeartRateMeasurement also finds "
        "RestingHeartRateMeasurement thanks to the class hierarchy.",
        """SELECT ?participant ?date ?type ?bpm WHERE {
  ?m rdf:type ?type ; noes:heartRateValue ?bpm .
  ?act noes:hasMeasurement ?m ; noes:recordedAt/time:inXSDDate ?date .
  ?p ?link ?act ; noes:participantId ?participant .
  FILTER(?link IN (noes:hasDailyActivity, noes:hasHourlyActivity))
  ?type rdfs:subClassOf* noes:HeartRateMeasurement .
} ORDER BY ?participant ?date LIMIT 50""",
    ),
    "3. Cross-source link: who has data on the same day?": (
        "All participants share the same data:date/YYYY-MM-DD node: "
        "the link is explicit, with no string-based join.",
        """SELECT ?date (COUNT(DISTINCT ?participant) AS ?participants)
       (GROUP_CONCAT(DISTINCT ?participant; separator=", ") AS ?participant_list) WHERE {
  ?act noes:recordedAt ?d . ?d time:inXSDDate ?date .
  ?p ?link ?act ; noes:participantId ?participant .
  FILTER(?link IN (noes:hasDailyActivity, noes:hasHourlyActivity))
} GROUP BY ?date HAVING (COUNT(DISTINCT ?participant) > 1)
ORDER BY DESC(?participants) ?date LIMIT 30""",
    ),
    "4. Provenance: where does each piece of data come from?": (
        "Each activity points to its Dataset, which is linked to the "
        "Bronze -> Silver -> Gold chain (PROV-O).",
        """SELECT ?dataset (COUNT(DISTINCT ?act) AS ?activities) ?processing WHERE {
  ?act noes:belongsToDataset ?ds . ?ds rdfs:label ?dataset ;
       noes:wasProcessedBy ?proc . ?proc rdfs:label ?processing .
} GROUP BY ?dataset ?processing""",
    ),
    "5. Decision support: days under 5,000 steps": (
        "A simple alert written directly on the graph.",
        """SELECT ?participant ?date ?steps WHERE {
  ?p noes:participantId ?participant ; noes:hasDailyActivity ?act .
  ?act noes:recordedAt/time:inXSDDate ?date ; noes:hasMeasurement ?m .
  ?m rdf:type noes:StepCount ; noes:stepCount ?steps .
  FILTER(?steps < 5000)
} ORDER BY ?steps LIMIT 30""",
    ),
}


# --------------------------------------------------------------------------- #
# SHACL validation: detect cross / contradictory data
# --------------------------------------------------------------------------- #
SHAPES_TTL = f"""
@prefix sh: <{SH}> .
@prefix noes: <{NOES}> .
@prefix xsd: <{XSD}> .
@prefix time: <{TIME}> .

noes:ParticipantShape a sh:NodeShape ; sh:targetClass noes:Participant ;
  sh:property [ sh:path noes:participantId ; sh:minCount 1 ; sh:maxCount 1 ;
     sh:message "A participant must have exactly one identifier." ] .

noes:ActivityShape a sh:NodeShape ; sh:targetClass noes:Activity ;
  sh:property [ sh:path noes:recordedAt ; sh:minCount 1 ; sh:maxCount 1 ;
     sh:message "An activity must be linked to exactly one date." ] ;
  sh:property [ sh:path noes:belongsToDataset ; sh:minCount 1 ;
     sh:message "Missing provenance: the activity has no Dataset." ] .

noes:StepShape a sh:NodeShape ; sh:targetClass noes:StepCount ;
  sh:property [ sh:path noes:stepCount ; sh:minCount 1 ; sh:maxCount 1 ;
     sh:datatype xsd:integer ; sh:minInclusive 0 ;
     sh:message "Conflict: a step measurement must have ONE integer value >= 0." ] .

noes:CalorieShape a sh:NodeShape ; sh:targetClass noes:CalorieMeasurement ;
  sh:property [ sh:path noes:calorieValue ; sh:maxCount 1 ; sh:minInclusive 0 ;
     sh:message "Conflict: a calorie measurement must have ONE value >= 0." ] .

noes:HeartRateShape a sh:NodeShape ; sh:targetClass noes:HeartRateMeasurement ;
  sh:property [ sh:path noes:heartRateValue ; sh:maxCount 1 ;
     sh:minInclusive 20 ; sh:maxInclusive 250 ;
     sh:message "Heart rate outside the plausible range (20-250) or duplicated." ] .
"""


def validate(g: Graph) -> tuple[bool, pd.DataFrame]:
    """Returns (conforms, violations table)."""
    from pyshacl import validate as shacl_validate

    shapes = Graph().parse(data=SHAPES_TTL, format="turtle")
    conforms, report_graph, _ = shacl_validate(
        g, shacl_graph=shapes, ont_graph=load_ontology(), inference="rdfs",
        abort_on_first=False, allow_warnings=True,
    )
    rows = []
    for r in report_graph.subjects(RDF.type, SH.ValidationResult):
        rows.append({
            "node": str(report_graph.value(r, SH.focusNode)).replace(str(DATA), "data:"),
            "property": str(report_graph.value(r, SH.resultPath) or "").replace(str(NOES), "noes:"),
            "value": str(report_graph.value(r, SH.value) or ""),
            "message": str(report_graph.value(r, SH.resultMessage) or ""),
        })
    return bool(conforms), pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# "Overlap / cross data" demo: flat table vs RDF graph
# --------------------------------------------------------------------------- #
def overlap_demo(g: Graph, record: dict) -> dict:
    """Loads the same observation twice, then a contradictory version, on a
    COPY of the graph, and compares with a flat table."""
    work = Graph()
    for ns, uri in g.namespaces():
        work.bind(ns, uri)
    work += g

    flat = pd.DataFrame([record, record])           # flat table: 2 identical rows
    n0 = len(work)
    add_daily(work, record, DATASET_DEMO, "append")
    n1 = len(work)
    add_daily(work, record, DATASET_DEMO, "append")  # same data, 2nd source
    n2 = len(work)

    conflicting = dict(record, steps=float(record.get("steps") or 0) + 1234)
    add_daily(work, conflicting, DATASET_DEMO, "append")  # another source, different value
    n3 = len(work)
    ok, violations = validate(work)
    return {
        "flat_rows": len(flat),
        "flat_duplicates": int(flat.duplicated().sum()),
        "triples_after_first_load": n1 - n0,
        "triples_after_duplicate_load": n2 - n1,
        "triples_after_conflicting_load": n3 - n2,
        "conforms": ok,
        "violations": violations,
        "conflict_uri": str(daily_uri(record["id"], record["date"])),
    }


# --------------------------------------------------------------------------- #
# Visualization (pyvis) and class hierarchy
# --------------------------------------------------------------------------- #
_COLORS = {
    "Participant": "#8050df", "DailyActivity": "#27ad62", "HourlyActivity": "#2698eb",
    "TimeRecord": "#f2a93b", "Dataset": "#e4572e", "Measurement": "#9aa5b1",
}


def _short(uri) -> str:
    s = str(uri)
    for base in (str(DATA), str(NOES)):
        if s.startswith(base):
            return s[len(base):]
    return s


def class_hierarchy(g: Graph) -> pd.DataFrame:
    rows = []
    for c, parent in g.subject_objects(RDFS.subClassOf):
        if str(c).startswith(str(NOES)) and str(parent).startswith(str(NOES)):
            rows.append({"class": _short(c), "subclass of": _short(parent)})
    return pd.DataFrame(rows).sort_values(["subclass of", "class"]).reset_index(drop=True)



def participant_hub_figure(g: Graph):
    """Return a full-width radial Gold-dataset hub with readable participant labels."""
    import math
    import plotly.graph_objects as go

    participant_rows = []
    for p in set(g.subjects(RDF.type, NOES.Participant)):
        pid = g.value(p, NOES.participantId)
        if pid is not None:
            participant_rows.append((str(pid), p))
    participant_rows.sort(key=lambda row: row[0])

    daily_activities = set()
    for _pid, participant in participant_rows:
        daily_activities.update(g.objects(participant, NOES.hasDailyActivity))

    n = len(participant_rows)
    if n == 0:
        return go.Figure(), [], []

    # Generate short ID labels that remain unique; full IDs stay in hover.
    labels = []
    for i, (pid, _uri) in enumerate(participant_rows):
        length = 7
        candidate = pid[:length]
        while sum(1 for other, _ in participant_rows if other.startswith(candidate)) > 1 and length < len(pid):
            length += 1
            candidate = pid[:length]
        labels.append(candidate)

    # Wider radius and generous margins make the ring legible with 71+ nodes.
    radius = 6.0 if n > 40 else 4.8
    coords = {}
    for i, (pid, _uri) in enumerate(participant_rows):
        angle = 2 * math.pi * i / n - math.pi / 2
        coords[pid] = (radius * math.cos(angle), radius * math.sin(angle))

    edge_x, edge_y = [], []
    for pid, _uri in participant_rows:
        x, y = coords[pid]
        edge_x.extend([0, x, None])
        edge_y.extend([0, y, None])

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=edge_x, y=edge_y, mode="lines",
        line=dict(color="rgba(113,132,157,0.38)", width=1.15),
        hoverinfo="skip", showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=[coords[pid][0] for pid, _ in participant_rows],
        y=[coords[pid][1] for pid, _ in participant_rows],
        mode="markers+text",
        text=labels,
        textposition="top center",
        textfont=dict(size=10, color="#25334a", family="Arial"),
        customdata=[[pid, f"Participant {i+1}"] for i, (pid, _uri) in enumerate(participant_rows)],
        marker=dict(
            size=25, color="#8064cf",
            line=dict(color="#ffffff", width=1.8), opacity=0.98,
        ),
        hovertemplate=(
            "<b>%{customdata[1]}</b><br>"
            "Full participant ID: %{customdata[0]}<br>"
            "Click to load participant details<extra></extra>"
        ),
        showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=[0], y=[0], mode="markers+text",
        text=[f"LifeSnaps Gold<br>{len(daily_activities):,} daily records"],
        textposition="middle center",
        textfont=dict(size=15, color="#ffffff", family="Arial"),
        marker=dict(
            size=104, color="#e76f3c", symbol="circle",
            line=dict(color="#a83b1d", width=3),
        ),
        hovertemplate=(
            "<b>LifeSnaps Gold Dataset</b><br>"
            f"Participants: {n:,}<br>Daily observations linked in RDF: {len(daily_activities):,}"
            "<extra></extra>"
        ),
        showlegend=False,
    ))
    extent = radius + 1.45
    fig.update_layout(
        autosize=True,
        height=850,
        margin=dict(l=55, r=55, t=55, b=55),
        paper_bgcolor="#f8fafc",
        plot_bgcolor="#f8fafc",
        showlegend=False,
        dragmode="pan",
        clickmode="event+select",
        xaxis=dict(visible=False, range=[-extent, extent], fixedrange=False, automargin=True),
        yaxis=dict(
            visible=False, range=[-extent, extent], fixedrange=False,
            scaleanchor="x", scaleratio=1, automargin=True,
        ),
        hoverlabel=dict(bgcolor="#172033", font_color="#ffffff"),
    )
    return fig, [pid for pid, _ in participant_rows], [str(uri) for _, uri in participant_rows]


def participant_daily_records(g: Graph, participant_id: str) -> list[dict]:
    """Resolve the exact participant URI from RDF, then return all daily rows."""
    p = None
    for subject, value in g.subject_objects(NOES.participantId):
        if str(value) == str(participant_id):
            p = subject
            break
    if p is None:
        p = participant_uri(participant_id)

    rows = []
    activities = sorted(set(g.objects(p, NOES.hasDailyActivity)), key=str)
    for act in activities:
        date_node = g.value(act, NOES.recordedAt)
        date_value = g.value(date_node, TIME.inXSDDate) if date_node else None
        row = {"Participant": participant_id,
               "Date": str(date_value) if date_value is not None else ""}
        for measurement in g.objects(act, NOES.hasMeasurement):
            types = sorted(g.objects(measurement, RDF.type), key=str)
            mtype = next((t for t in types if str(t).startswith(str(NOES))),
                         NOES.Measurement)
            name = _short(mtype)
            for pred, value in g.predicate_objects(measurement):
                if pred in (RDF.type, QUDT.hasUnit, NOES.qualityStatus):
                    continue
                row[_short(pred)] = _cell(value)
            unit = g.value(measurement, QUDT.hasUnit)
            if unit is not None:
                row[f"{name}_unit"] = _short(unit)
        rows.append(row)
    return rows


def participant_activity_count(g: Graph, participant_id: str) -> int:
    """Count daily observations for a participant using its actual RDF URI."""
    for subject, value in g.subject_objects(NOES.participantId):
        if str(value) == str(participant_id):
            return len(set(g.objects(subject, NOES.hasDailyActivity)))
    return 0


def subgraph_html(g: Graph, pid: str, max_days: int = 3, height: str = "620px") -> str:
    from pyvis.network import Network

    net = Network(height=height, width="100%", directed=True, bgcolor="#ffffff",
                  cdn_resources="in_line")
    p = participant_uri(pid)
    net.add_node(str(p), label=f"Participant\n{pid}", color=_COLORS["Participant"], size=34,
                 title=str(p))
    acts = sorted(
        (a for pred in (NOES.hasDailyActivity, NOES.hasHourlyActivity) for a in g.objects(p, pred)),
        key=str,
    )
    days = []
    for a in acts:
        d = g.value(a, NOES.recordedAt)
        if d is not None and d not in days:
            days.append(d)
    keep_days = set(sorted(days, key=str)[-max_days:])
    shown_ds = set()
    for a in acts:
        d = g.value(a, NOES.recordedAt)
        if d not in keep_days:
            continue
        kind = "DailyActivity" if (a, RDF.type, NOES.DailyActivity) in g else "HourlyActivity"
        net.add_node(str(a), label=_short(a).split("/", 2)[-1], color=_COLORS[kind], size=20,
                     title=str(a))
        net.add_edge(str(p), str(a), label="hasDailyActivity" if kind == "DailyActivity"
                     else "hasHourlyActivity")
        net.add_node(str(d), label=str(g.value(d, TIME.inXSDDate)), color=_COLORS["TimeRecord"],
                     shape="box", size=16)
        net.add_edge(str(a), str(d), label="recordedAt")
        ds = g.value(a, NOES.belongsToDataset)
        if ds is not None:
            if ds not in shown_ds:
                net.add_node(str(ds), label=str(g.value(ds, RDFS.label)),
                             color=_COLORS["Dataset"], shape="database", size=22)
                shown_ds.add(ds)
            net.add_edge(str(a), str(ds), label="belongsToDataset")
        if kind == "DailyActivity":  # hourly measurements would make the graph unreadable
            for m in g.objects(a, NOES.hasMeasurement):
                mtype = next((t for t in g.objects(m, RDF.type)), NOES.Measurement)
                val = next((o for pr, o in g.predicate_objects(m)
                            if str(pr).endswith(("Value", "Count", "Duration", "Score"))), "")
                net.add_node(str(m), label=f"{_short(mtype)}\n{val}", color=_COLORS["Measurement"],
                             size=12, shape="ellipse")
                net.add_edge(str(a), str(m), label="hasMeasurement")
    net.set_options('{"physics":{"solver":"forceAtlas2Based","stabilization":{"iterations":150}},'
                    '"edges":{"font":{"size":9,"align":"middle"},"arrows":{"to":{"enabled":true}}},'
                    '"nodes":{"font":{"size":11}}}')
    return net.generate_html()

