from __future__ import annotations

import io
from decimal import Decimal

import pandas as pd
import rdflib.plugins.sparql
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF, RDFS, XSD
from rdflib.plugins.sparql import prepareQuery

import rdf_kg
from noesis import lifesnaps
from noesis.datasets import Dataset, load_table
from noesis.importer import DCT, NOES, PROV, SOSA, emit_ntriples, graph_base, mapping_columns, sample_ntriples

rdflib.plugins.sparql.SPARQL_LOAD_GRAPHS = False

FULL_GRAPH_LIMIT = 400_000
NAMESPACES = {
    "noes": NOES, "sosa": SOSA, "prov": PROV, "dct": DCT, "rdf": str(RDF), "rdfs": str(RDFS),
    "xsd": str(XSD), "time": str(rdf_kg.TIME), "qudt": str(rdf_kg.QUDT), "data": str(rdf_kg.DATA),
}


def prefix_block(dataset: Dataset) -> str:
    names = dict(NAMESPACES)
    if not dataset.builtin:
        names["ds"] = graph_base(dataset.slug)
    return "".join(f"PREFIX {key}: <{value}>\n" for key, value in names.items())


def stats(dataset: Dataset) -> dict:
    if dataset.builtin:
        meta = lifesnaps.graph_metadata()
        return {"triples": meta.get("triples"), "participants": meta.get("participants"),
                "records": (meta.get("daily_activities") or 0) + (meta.get("hourly_activities") or 0),
                "daily": meta.get("daily_activities"), "hourly": meta.get("hourly_activities"),
                "size_bytes": meta.get("size_bytes"), "file": "knowledge_graph/data.nt"}
    graph = dataset.meta.get("graph", {})
    file = dataset.folder / graph.get("file", "graph.nt")
    return {**graph, "size_bytes": file.stat().st_size if file.exists() else None,
            "file": f"data/datasets/{dataset.slug}/{file.name}"}


def full_graph_allowed(dataset: Dataset) -> bool:
    return (stats(dataset).get("triples") or 0) <= FULL_GRAPH_LIMIT


def participants_by_volume(dataset: Dataset) -> list[str]:
    table = dataset.tables[0]
    frame = load_table(table)
    measure_cols = [m.column for m in table.measures if m.column in frame]
    has_values = frame[frame[measure_cols].notna().any(axis=1)]
    return list(has_values[table.participant].value_counts().index)


def sample_graph(dataset: Dataset, participants: list[str]) -> Graph:
    if dataset.builtin:
        daily = load_table(dataset.table("daily"))
        hourly = load_table(dataset.table("hourly"))
        graph = rdf_kg.new_graph()
        hourly = hourly[hourly["id"].isin(participants)]
        first_days = hourly.groupby("id")["date"].transform(lambda d: d.isin(sorted(d.unique())[:3]))
        rdf_kg.load_dataframes(graph, daily[daily["id"].isin(participants)], hourly[first_days])
        return graph
    gold = pd.read_parquet(dataset.folder / "gold.parquet")
    gold["participant"] = gold["participant"].astype(str)
    graph = Graph()
    graph.parse(data=sample_ntriples(dataset.meta, gold, participants), format="nt")
    return graph


def full_graph(dataset: Dataset) -> Graph:
    if dataset.builtin:
        graph = Graph()
        graph.parse(lifesnaps.GRAPH_FILE, format="nt")
        graph += rdf_kg.load_ontology()
        return graph
    graph = Graph()
    graph.parse(dataset.folder / dataset.meta["graph"]["file"], format="nt")
    return graph


def shorten(term, dataset: Dataset):
    if term is None:
        return None
    if isinstance(term, Literal):
        value = term.toPython()
        if isinstance(value, Decimal):
            return float(value)
        return value.isoformat() if hasattr(value, "isoformat") else value
    if isinstance(term, BNode):
        return f"_:{term}"
    text = str(term)
    if not dataset.builtin and text.startswith(graph_base(dataset.slug)):
        return "ds:" + text[len(graph_base(dataset.slug)):]
    for prefix, base in NAMESPACES.items():
        if text.startswith(base):
            return f"{prefix}:{text[len(base):]}"
    return text


def _uses_service(node) -> bool:
    if getattr(node, "name", None) == "ServiceGraphPattern":
        return True
    if isinstance(node, dict):
        return any(_uses_service(value) for value in node.values())
    if isinstance(node, (list, tuple)):
        return any(_uses_service(value) for value in node)
    return False


def run_query(graph: Graph, dataset: Dataset, query: str) -> pd.DataFrame:
    prepared = prepareQuery(prefix_block(dataset) + query)
    if _uses_service(prepared.algebra):
        raise ValueError("SERVICE is not allowed: queries only run on the loaded graph.")
    result = graph.query(prepared)
    columns = [str(v) for v in result.vars]
    return pd.DataFrame([[shorten(cell, dataset) for cell in row] for row in result], columns=columns)


def class_counts(graph: Graph, dataset: Dataset) -> pd.DataFrame:
    counts = {}
    for _, cls in graph.subject_objects(RDF.type):
        counts[cls] = counts.get(cls, 0) + 1
    frame = pd.DataFrame({"Class": [shorten(c, dataset) for c in counts], "Instances": list(counts.values())})
    frame = frame[~frame["Class"].astype(str).str.startswith(("owl:", "http://www.w3.org/2002/07/owl"))]
    return frame.sort_values("Instances", ascending=False).reset_index(drop=True)


def presets(dataset: Dataset, participant: str | None = None) -> dict[str, tuple[str, str]]:
    if dataset.builtin:
        names = ["Instances per class", "Heart-rate measurements", "Participants active on the same day",
                 "Where each record comes from", "Days under 5,000 steps"]
        notes = [
            "Counts every resource by class, including parent classes from the ontology.",
            "Resting and hourly heart rate together, found through the class hierarchy.",
            "Days shared by several participants, linked through one date node.",
            "Each activity points to its dataset and to the Bronze, Silver and Gold steps.",
            "Low-activity days, read directly from the graph.",
        ]
        queries = [q for _, q in rdf_kg.PRESET_QUERIES.values()]
        return {n: (note, q) for n, note, q in zip(names, notes, queries)}

    time_pred = "noes:studyDay" if dataset.meta["time_kind"] == "day" else "sosa:resultTime"
    measures = [m.column for m in dataset.tables[0].measures]
    first = measures[0] if measures else ""
    who = participant or ""
    return {
        "Participants and records": (
            "How many records each participant has in the graph.",
            "SELECT ?participant (COUNT(?record) AS ?records) WHERE {\n"
            "  ?p a noes:Participant ; noes:participantId ?participant .\n"
            "  ?record sosa:hasFeatureOfInterest ?p .\n"
            "} GROUP BY ?participant ORDER BY DESC(?records)"),
        "Summary per measurement": (
            "Number of observations and value range for each measured column.",
            "SELECT ?measurement (COUNT(?obs) AS ?observations) (MIN(?v) AS ?min)\n"
            "       (AVG(?v) AS ?mean) (MAX(?v) AS ?max) WHERE {\n"
            "  ?obs sosa:observedProperty ?prop ; sosa:hasSimpleResult ?v .\n"
            "  ?prop rdfs:label ?measurement .\n"
            "} GROUP BY ?measurement ORDER BY ?measurement"),
        "Records of one participant": (
            "Every record of one participant with its time and values.",
            "SELECT ?time ?measurement ?value WHERE {\n"
            f'  ?p noes:participantId "{who}" .\n'
            f"  ?record sosa:hasFeatureOfInterest ?p ; {time_pred} ?time ; sosa:hasMember ?obs .\n"
            "  ?obs sosa:observedProperty/rdfs:label ?measurement ; sosa:hasSimpleResult ?value .\n"
            "} ORDER BY ?time ?measurement LIMIT 200"),
        "Where each record comes from": (
            "Provenance: dataset, source file and row number of each record.",
            "SELECT ?record ?dataset ?file ?row WHERE {\n"
            "  ?record prov:wasDerivedFrom ?d ; noes:sourceRow ?row .\n"
            "  ?d rdfs:label ?dataset ; prov:wasDerivedFrom/rdfs:label ?file .\n"
            "} ORDER BY ?row LIMIT 50"),
        f"Highest {first} values": (
            f"The records with the highest {first}.",
            "SELECT ?participant ?time ?value WHERE {\n"
            f'  ?prop rdfs:label "{first}" .\n'
            "  ?obs sosa:observedProperty ?prop ; sosa:hasSimpleResult ?value .\n"
            f"  ?record sosa:hasMember ?obs ; {time_pred} ?time ;\n"
            "          sosa:hasFeatureOfInterest/noes:participantId ?participant .\n"
            "} ORDER BY DESC(?value) LIMIT 30"),
    }


def _shapes(dataset: Dataset) -> str:
    time_pred = "noes:studyDay" if dataset.meta["time_kind"] == "day" else "sosa:resultTime"
    return f"""
{prefix_block(dataset).replace("PREFIX ", "@prefix ").replace(">\n", "> .\n")}
@prefix sh: <http://www.w3.org/ns/shacl#> .

noes:RecordShape a sh:NodeShape ; sh:targetClass sosa:ObservationCollection ;
  sh:property [ sh:path sosa:hasFeatureOfInterest ; sh:minCount 1 ; sh:maxCount 1 ;
     sh:message "A record must belong to exactly one participant." ] ;
  sh:property [ sh:path {time_pred} ; sh:minCount 1 ; sh:maxCount 1 ;
     sh:message "A record must have exactly one time value." ] ;
  sh:property [ sh:path prov:wasDerivedFrom ; sh:minCount 1 ;
     sh:message "Missing provenance: the record has no source dataset." ] .

noes:ObservationShape a sh:NodeShape ; sh:targetObjectsOf sosa:hasMember ;
  sh:property [ sh:path sosa:hasSimpleResult ; sh:minCount 1 ; sh:maxCount 1 ;
     sh:datatype xsd:decimal ;
     sh:message "Conflict: an observation must have one numeric value." ] ;
  sh:property [ sh:path sosa:observedProperty ; sh:minCount 1 ; sh:maxCount 1 ;
     sh:message "An observation must say what was measured." ] .
"""


def validate(graph: Graph, dataset: Dataset) -> tuple[bool, pd.DataFrame]:
    if dataset.builtin:
        conforms, violations = rdf_kg.validate(graph)
        return conforms, violations.rename(columns=str.capitalize)
    from pyshacl import validate as shacl_validate

    shapes = Graph().parse(data=_shapes(dataset), format="turtle")
    conforms, report, _ = shacl_validate(graph, shacl_graph=shapes, inference="none",
                                         abort_on_first=False, allow_warnings=True)
    sh = "http://www.w3.org/ns/shacl#"
    rows = []
    for result in report.subjects(RDF.type, URIRef(sh + "ValidationResult")):
        rows.append({
            "Node": shorten(report.value(result, URIRef(sh + "focusNode")), dataset),
            "Property": shorten(report.value(result, URIRef(sh + "resultPath")), dataset),
            "Value": shorten(report.value(result, URIRef(sh + "value")), dataset),
            "Message": str(report.value(result, URIRef(sh + "resultMessage")) or ""),
        })
    return bool(conforms), pd.DataFrame(rows, columns=["Node", "Property", "Value", "Message"])


def records_of(graph: Graph, dataset: Dataset, participant: str) -> pd.DataFrame:
    if dataset.builtin:
        query = (
            "SELECT ?record ?date ?hour WHERE {\n"
            f'  ?p noes:participantId "{participant}"^^xsd:string ; ?link ?record .\n'
            "  FILTER(?link IN (noes:hasDailyActivity, noes:hasHourlyActivity))\n"
            "  ?record noes:recordedAt/time:inXSDDate ?date .\n"
            "  OPTIONAL { ?record noes:hourOfDay ?hour }\n"
            "} ORDER BY ?date ?hour")
    else:
        time_pred = "noes:studyDay" if dataset.meta["time_kind"] == "day" else "sosa:resultTime"
        query = (
            "SELECT ?record ?time WHERE {\n"
            f'  ?p noes:participantId "{participant}" .\n'
            f"  ?record sosa:hasFeatureOfInterest ?p ; {time_pred} ?time .\n"
            "} ORDER BY ?time")
    return run_query(graph, dataset, query)


def describe(graph: Graph, dataset: Dataset, iri: str) -> pd.DataFrame:
    node = URIRef(expand(iri, dataset))
    children = (URIRef(NOES + "hasMeasurement"), URIRef(SOSA + "hasMember"))
    rows = [("Record", predicate, value) for predicate, value in sorted(graph.predicate_objects(node))]
    for predicate in children:
        for child in sorted(graph.objects(node, predicate)):
            name = str(child).rstrip("/").rsplit("/", 1)[-1]
            rows += [(name, p, value) for p, value in sorted(graph.predicate_objects(child))]
    return pd.DataFrame([{"Node": name, "Predicate": shorten(p, dataset), "Object": str(shorten(value, dataset))}
                         for name, p, value in rows], columns=["Node", "Predicate", "Object"])


MEMBER_PREDICATES = (URIRef(NOES + "hasMeasurement"), URIRef(SOSA + "hasMember"))
KIND_ORDER = {"participant": 0, "class": 1, "resource": 2, "literal": 3}


def _is_number(term) -> bool:
    if not isinstance(term, Literal):
        return False
    value = term.toPython()
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def number_text(value) -> str:
    value = float(value)
    return f"{int(value):,}" if value.is_integer() else f"{value:,.2f}".rstrip("0").rstrip(".")


def literal_text(term: Literal) -> str:
    value = term.toPython()
    if not _is_number(term):
        return value.isoformat() if hasattr(value, "isoformat") else str(value)
    return number_text(value)


def _name(graph: Graph, node) -> str:
    label = graph.value(node, RDFS.label)
    return str(label) if label is not None else str(node).rstrip("/").rsplit("/", 1)[-1]


def record_links(graph: Graph, dataset: Dataset, iri: str) -> dict:
    node = URIRef(expand(iri, dataset))

    def neighbour(term, predicate, outgoing: bool) -> dict:
        if isinstance(term, Literal):
            kind, text = "literal", literal_text(term)
        elif predicate == RDF.type:
            kind, text = "class", shorten(term, dataset)
        elif (term, RDF.type, URIRef(NOES + "Participant")) in graph:
            kind, text = "participant", str(graph.value(term, URIRef(NOES + "participantId")) or _name(graph, term))
        else:
            kind, text = "resource", _name(graph, term)
        return {"kind": kind, "text": text, "iri": None if kind == "literal" else shorten(term, dataset),
                "predicate": shorten(predicate, dataset), "outgoing": outgoing}

    around = [neighbour(s, p, False) for s, p in graph.subject_predicates(node)]
    around += [neighbour(o, p, True) for p, o in graph.predicate_objects(node) if p not in MEMBER_PREDICATES]
    members = []
    for child in sorted(o for p, o in graph.predicate_objects(node) if p in MEMBER_PREDICATES):
        details = sorted(graph.predicate_objects(child))
        members.append({
            "iri": shorten(child, dataset), "text": _name(graph, child),
            "values": [(shorten(p, dataset), literal_text(o)) for p, o in details if _is_number(o)],
            "details": [(shorten(p, dataset), literal_text(o) if isinstance(o, Literal) else shorten(o, dataset))
                        for p, o in details if not _is_number(o)]})
    around.sort(key=lambda n: (KIND_ORDER[n["kind"]], n["predicate"]))
    member_predicate = next((shorten(p, dataset) for p, _ in graph.predicate_objects(node)
                             if p in MEMBER_PREDICATES), None)
    return {"iri": iri, "around": around, "members": members, "member_predicate": member_predicate}


def record_turtle(graph: Graph, dataset: Dataset, iri: str) -> str:
    node = URIRef(expand(iri, dataset))
    part = Graph(bind_namespaces="none")
    for prefix, base in NAMESPACES.items():
        part.bind(prefix, base)
    if not dataset.builtin:
        part.bind("ds", graph_base(dataset.slug))
    for subject, predicate in graph.subject_predicates(node):
        part.add((subject, predicate, node))
    for predicate, value in graph.predicate_objects(node):
        part.add((node, predicate, value))
        if predicate in MEMBER_PREDICATES:
            part.bind("m", str(value).rsplit("/", 1)[0] + "/")
            for child_predicate, child_value in graph.predicate_objects(value):
                part.add((value, child_predicate, child_value))
    for term in set(part.subjects()) | set(part.objects()):
        parent = str(term).rsplit("/", 1)[0]
        name = parent.rsplit("/", 1)[-1]
        if isinstance(term, URIRef) and term != node and name.isalpha() and name not in NAMESPACES:
            part.bind(name, parent + "/")
    return part.serialize(format="turtle")


def demo_source(dataset: Dataset) -> tuple[pd.DataFrame, str, list[str]]:
    if dataset.builtin:
        return load_table(dataset.table("daily")), "id", ["steps"]
    gold = pd.read_parquet(dataset.folder / "gold.parquet")
    gold["participant"] = gold["participant"].astype(str)
    return gold, "participant", mapping_columns(dataset.meta)[0]


def duplicate_demo(dataset: Dataset, participant: str) -> dict | None:
    frame, participant_col, measures = demo_source(dataset)
    rows = frame[(frame[participant_col].astype(str) == participant) & frame[measures].notna().any(axis=1)]
    if rows.empty:
        return None
    row = rows.iloc[[0]].copy()
    measure = next(m for m in measures if pd.notna(row.iloc[0][m]))
    graph = Graph()
    if dataset.builtin:
        def load(source: pd.DataFrame) -> None:
            rdf_kg.add_daily(graph, source.iloc[0].to_dict(), rdf_kg.DATASET_DEMO, "append")
    else:
        all_measures, attributes, units = mapping_columns(dataset.meta)

        def load(source: pd.DataFrame) -> None:
            buffer = io.StringIO()
            emit_ntriples(buffer, dataset.meta, source, all_measures, attributes, units)
            graph.parse(data=buffer.getvalue(), format="nt")

    load(row)
    first = len(graph)
    load(row)
    second = len(graph) - first
    value = row.iloc[0][measure]
    changed_value = round(float(value) * 1.1) if float(value).is_integer() else round(float(value) * 1.1, 1)
    changed = row.copy()
    changed[measure] = changed_value
    load(changed)
    third = len(graph) - first - second
    conforms, violations = validate(graph, dataset)
    record = next(graph.subjects(MEMBER_PREDICATES[0], None), None) or next(graph.subjects(MEMBER_PREDICATES[1], None))
    return {"record": shorten(record, dataset), "measure": measure, "value": number_text(value),
            "changed": number_text(changed_value), "first": first, "second": second, "third": third,
            "conforms": conforms, "violations": violations}


def expand(short: str, dataset: Dataset) -> str:
    prefix, _, rest = short.partition(":")
    if prefix == "ds" and not dataset.builtin:
        return graph_base(dataset.slug) + rest
    return NAMESPACES[prefix] + rest if prefix in NAMESPACES else short
