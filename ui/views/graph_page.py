from html import escape

import pandas as pd
import streamlit as st

import rdf_kg
from noesis import graph as kg
from ui import charts
from ui import components as ui
from ui.data import current_dataset, participant_label

dataset = current_dataset()
label = participant_label(dataset)
stats = kg.stats(dataset)


@st.cache_resource(show_spinner=False, max_entries=1)
def load_graph(slug: str, participants: tuple[str, ...], full: bool, version: str):
    return kg.full_graph(dataset) if full else kg.sample_graph(dataset, list(participants))


@st.cache_data(show_spinner=False, max_entries=4)
def ranked_participants(slug: str, version: str) -> list[str]:
    return kg.participants_by_volume(dataset)


def record_label(row) -> str:
    if dataset.builtin:
        hour = row.get("hour")
        return ui.day(pd.Timestamp(str(row["date"]))) + (f", {int(hour):02d}:00" if pd.notna(hour) else "")
    return f"Day {row['time']}" if dataset.meta["time_kind"] == "day" else str(row["time"])


def note_metric(column, name: str, value) -> None:
    column.metric(name, ui.number(value), border=True)


def triples(count: int) -> str:
    return f"{count:,} triple" + ("" if count == 1 else "s")


def show_violations(violations: pd.DataFrame) -> None:
    filled = violations.notna() & ~violations.astype(str).isin(["None", "nan", ""])
    shown = violations.loc[:, filled.any()]
    st.dataframe(shown, hide_index=True, width="stretch", height=ui.table_height(len(shown)))


if dataset.builtin:
    description = "LifeSnaps as RDF, described with the NOESIS ontology, SOSA, PROV-O and OWL-Time."
    cards = [("Triples", stats["triples"]), ("Participants", stats["participants"]),
             ("Daily activities", stats["daily"]), ("Hourly activities", stats["hourly"])]
else:
    description = (f"{dataset.name} as RDF: participants, records and observations described with SOSA, "
                   "with the source row of each record kept through PROV-O.")
    cards = [("Triples", stats.get("triples")), ("Participants", stats.get("participants")),
             ("Records", stats.get("records")), ("Observations", stats.get("observations"))]
ui.page_header("Knowledge graph", description)
for column, (name, value) in zip(st.columns(4), cards):
    note_metric(column, name, value)

version = str(stats.get("size_bytes"))
ranked = ranked_participants(dataset.slug, version)
with ui.card("scope"):
    allowed = kg.full_graph_allowed(dataset)
    if allowed:
        left, middle, right = st.columns([1.2, 1, 2.2], vertical_alignment="bottom")
        scope = left.segmented_control("Queries run on", ["Sample", "Full graph"], default="Sample",
                                       key=f"kg_scope_{dataset.slug}") or "Sample"
    else:
        middle, right = st.columns([1, 3.2], vertical_alignment="bottom")
        scope = "Sample"
    full = scope == "Full graph"
    size = middle.selectbox("Participants in the sample", [5, 10, 20], key="kg_sample_size", disabled=full)
    chosen = tuple(ranked[:size])
    if full:
        right.caption(f"All {ui.number(stats.get('triples'))} triples are loaded in memory.")
    elif allowed:
        right.caption("The sample keeps the participants with the most records. Switch to the full graph to "
                      "query everything.")
    else:
        right.caption(f"The full graph has {ui.number(stats.get('triples'))} triples, too heavy to load in this "
                      f"app. Queries run on the {size} participants with the most records"
                      + (", with three days of hourly data each." if dataset.builtin else "."))

with st.spinner("Loading the graph"):
    graph = load_graph(dataset.slug, () if full else chosen, full, version)
graph_key = f"{dataset.slug}|{full}|{','.join(chosen)}|{version}"

overview, explore, sparql, integrity = st.tabs(["Overview", "Explore", "SPARQL", "Integrity"])

with overview:
    left, right = st.columns([1.4, 1], gap="medium")
    with left, ui.card("classes"):
        counts = kg.class_counts(graph, dataset).head(14)
        ui.card_title("Resources by class", f"{len(graph):,} triples loaded")
        st.plotly_chart(charts.horizontal_counts(counts, "Class", "Instances"), width="stretch",
                        config=charts.CONFIG, theme=None)
    with right, ui.card("vocab"):
        ui.card_title("How the data is described")
        if dataset.builtin:
            ui.key_values([("Participants", "noes:Participant, one per LifeSnaps ID"),
                           ("Activities", "noes:DailyActivity and noes:HourlyActivity"),
                           ("Measurements", "Steps, heart rate, sleep and more, with QUDT units"),
                           ("Time", "One shared node per date, OWL-Time"),
                           ("Provenance", "Dataset and Bronze, Silver, Gold steps, PROV-O"),
                           ("Stored in", f"{stats['file']}, {ui.size(stats['size_bytes'])}")])
            st.html('<p class="nx-card-title" style="margin-top:14px">Class hierarchy</p>')
            st.dataframe(rdf_kg.class_hierarchy(graph).rename(columns=str.capitalize), hide_index=True,
                         width="stretch", height=260)
        else:
            ui.key_values([("Participants", "noes:Participant, one per ID"),
                           ("Records", "sosa:ObservationCollection, one per participant and time"),
                           ("Observations", "sosa:Observation values, one per measured column"),
                           ("Time", "noes:studyDay" if dataset.meta["time_kind"] == "day" else "sosa:resultTime"),
                           ("Provenance", "prov:wasDerivedFrom the dataset, plus the source row"),
                           ("Stored in", f"{stats['file']}, {ui.size(stats.get('size_bytes'))}")])
            st.html('<p class="nx-card-title" style="margin-top:14px">Measured properties</p>')
            st.dataframe([{"Property": m.column, "Unit": m.unit} for m in dataset.tables[0].measures],
                         hide_index=True, width="stretch", height=240)

people = sorted({str(v) for v in kg.run_query(
    graph, dataset, "SELECT ?id WHERE { ?p a noes:Participant ; noes:participantId ?id }")["id"]},
    key=lambda pid: ranked.index(pid) if pid in ranked else len(ranked))

with explore:
    record = None
    with ui.card("explore_pick"):
        ui.card_title("Pick a record", "Records of one participant in the loaded graph.")
        if not people:
            st.info("The loaded graph has no participants.")
        else:
            who_col, record_col, iri_col = st.columns([1, 1, 1.6], vertical_alignment="bottom")
            who = who_col.selectbox("Participant", people, format_func=label, key=f"kg_who_{dataset.slug}")
            found = kg.records_of(graph, dataset, who)
            index = record_col.selectbox(f"Record ({len(found):,} in the graph)", list(found.index),
                                         format_func=lambda i: record_label(found.loc[i]),
                                         key=f"kg_rec_{dataset.slug}_{who}") if len(found) else None
            record = None if index is None else found.loc[index, "record"]
            if record:
                iri_col.html(f'<p class="nx-muted">IRI</p><p class="nx-mono">{escape(record)}</p>')
    if record:
        with ui.card("explore_record"):
            title, switch = st.columns([2, 1], vertical_alignment="center")
            with title:
                ui.card_title("This record in the graph", "The record, the nodes it links to, then each "
                                                          "measurement and its values.")
            view = switch.segmented_control("View", ["Graph", "Triples", "Turtle"], default="Graph",
                                            key="kg_record_view", label_visibility="collapsed") or "Graph"
            if view == "Graph":
                links = kg.record_links(graph, dataset, record)
                st.plotly_chart(charts.record_graph(links, record_label(found.loc[index]), label), width="stretch",
                                config=charts.CONFIG, theme=None, key=f"kg_graph_{record}")
                st.caption("Arrows follow the RDF direction, from subject to object. Hover a node for its full "
                           "IRI and details.")
            elif view == "Triples":
                st.dataframe(kg.describe(graph, dataset, record), hide_index=True, width="stretch", height=420)
            else:
                st.code(kg.record_turtle(graph, dataset, record), language="turtle", height=420, wrap_lines=True)

with sparql:
    presets = kg.presets(dataset, ranked[0] if ranked else None)
    names = list(presets)
    left, right = st.columns([1, 2.2], gap="medium")
    with left, ui.card("saved"):
        ui.card_title("Saved queries")
        pick = st.radio("Saved queries", names, key=f"kg_preset_{dataset.slug}", label_visibility="collapsed")
        st.caption(presets[pick][0])
    with right, ui.card("editor"):
        index = names.index(pick)
        st.text_area("SPARQL query", presets[pick][1], height=220, key=f"sparql_editor_{dataset.slug}_{index}")
        hint, run_col = st.columns([3, 1], vertical_alignment="center")
        hint.caption("Prefixes noes, sosa, prov, rdf, rdfs, xsd, time and qudt are declared for you"
                     + ("." if dataset.builtin else ", and ds for this dataset."))
        if run_col.button("Run query", type="primary", width="stretch", icon=":material/play_arrow:"):
            query = st.session_state[f"sparql_editor_{dataset.slug}_{index}"]
            try:
                with st.spinner("Running the query"):
                    st.session_state["kg_result"] = (graph_key, kg.run_query(graph, dataset, query), None)
            except Exception as exc:
                st.session_state["kg_result"] = (graph_key, None, f"{type(exc).__name__}: {exc}")
        stored = st.session_state.get("kg_result")
        if stored and stored[0] == graph_key:
            _, result, error = stored
            if error:
                st.error(f"The query could not run. {error}")
            elif result.empty:
                st.info("The query ran and returned no rows on the loaded graph.")
            else:
                st.html(f'<p class="nx-muted">{len(result):,} rows on the loaded graph.</p>')
                st.dataframe(result, hide_index=True, width="stretch", height=ui.table_height(len(result)),
                             column_config=ui.number_columns(result))
                st.download_button("Download CSV", result.to_csv(index=False).encode("utf-8"), "query_result.csv",
                                   "text/csv", icon=":material/download:")

with integrity:
    with ui.card("shacl"):
        ui.card_title("Integrity checks", "SHACL shapes describe what a valid graph looks like: one ID per "
                                          "participant, one time per record, one value per measurement.")
        if st.button("Run checks on the loaded graph", type="primary", icon=":material/rule:"):
            with st.spinner(f"Checking {len(graph):,} triples"):
                st.session_state["kg_shacl"] = (graph_key, *kg.validate(graph, dataset))
        stored = st.session_state.get("kg_shacl")
        if stored and stored[0] == graph_key:
            _, conforms, violations = stored
            if conforms:
                ui.show_badge("No violations", "success", "Every shape is respected in the loaded graph.")
            else:
                ui.show_badge(f"{len(violations):,} violations", "error",
                              "Each row is a node that breaks a shape.")
                show_violations(violations)

    with ui.card("duplicates"):
        ui.card_title("Duplicates and conflicts", "Loads one record twice, then again with a different value, "
                                                  "into an empty graph. A table keeps every copy. The graph keeps "
                                                  "one, because the record IRI comes from the participant and the "
                                                  "time, and SHACL flags the conflicting value.")
        if people:
            pick, run_col = st.columns([1.2, 1], vertical_alignment="bottom")
            who = pick.selectbox("Participant", people, format_func=label, key=f"kg_demo_who_{dataset.slug}")
            if run_col.button("Run the test", icon=":material/content_copy:"):
                with st.spinner("Loading the record three times"):
                    st.session_state["kg_demo"] = (dataset.slug, who, kg.duplicate_demo(dataset, who))
        stored = st.session_state.get("kg_demo")
        if stored and stored[0] == dataset.slug:
            _, who, demo = stored
            if demo is None:
                st.info(f"{label(who)} has no record with a value to test.")
            else:
                ui.key_values([
                    ("Record", demo["record"]),
                    ("In a table", "2 rows after two loads, so 1 duplicate to remove"),
                    ("First load", triples(demo["first"])),
                    ("Same record again", "+" + triples(demo["second"])),
                    ("Different value", f"{demo['measure']} {demo['changed']} instead of {demo['value']}: +"
                                        + triples(demo["third"])),
                ], mono_keys=("Record",))
                if demo["second"] == 0:
                    ui.show_badge("Duplicate absorbed", "success", "Same IRI, same triples: nothing to clean.")
                if demo["conforms"]:
                    ui.show_badge("Conflict not detected", "warning", "SHACL found no violation.")
                else:
                    ui.show_badge("Conflict detected", "error",
                                  f"SHACL flags {demo['measure']}: one measurement now has two values.")
                    show_violations(demo["violations"])
