from __future__ import annotations

import math
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

import rdf_kg as kg

def _participant_uri(g: kg.Graph, participant_id: str):
    """Resolve participant by its literal ID first; use deterministic URI as fallback."""
    wanted = str(participant_id).strip()

    for subject, value in g.subject_objects(kg.NOES.participantId):
        if str(value).strip() == wanted:
            return subject

    # rdf_kg.py creates participants under DATA/participant/<quoted-id>.
    candidate = kg.participant_uri(wanted)
    if (candidate, kg.RDF.type, kg.NOES.Participant) in g:
        return candidate

    return None


def _participant_rows(g: kg.Graph) -> list[tuple[str, Any]]:
    """Return (participant ID, RDF URI) pairs from actual graph individuals."""
    rows = []
    for participant in set(g.subjects(kg.RDF.type, kg.NOES.Participant)):
        pid = g.value(participant, kg.NOES.participantId)
        if pid is not None:
            rows.append((str(pid), participant))
    rows.sort(key=lambda item: item[0])
    return rows


def _participant_ids(g: kg.Graph) -> list[str]:
    return [pid for pid, _uri in _participant_rows(g)]


def _date_for_activity(g: kg.Graph, activity):
    date_node = g.value(activity, kg.NOES.recordedAt)
    if date_node is None:
        return None, "Unknown date"

    date_value = g.value(date_node, kg.TIME.inXSDDate)
    if date_value is None:
        date_value = g.value(date_node, kg.RDFS.label)

    return date_node, str(date_value) if date_value is not None else "Unknown date"


def _term_text(term) -> str:
    if term is None:
        return ""
    return str(term)


# ---------------------------------------------------------------------------
# Dataset-centred participant overview
# ---------------------------------------------------------------------------

def _overview_figure(g: kg.Graph, participant_rows: list[tuple[str, Any]]):
    """Create the radial hub: one Gold dataset node and one node per participant."""
    n = len(participant_rows)
    fig = go.Figure()
    if n == 0:
        return fig

    radius = 7.0 if n > 50 else 5.5
    xs, ys, labels, custom = [], [], [], []

    for i, (pid, _uri) in enumerate(participant_rows):
        angle = (2 * math.pi * i / n) - (math.pi / 2)
        xs.append(radius * math.cos(angle))
        ys.append(radius * math.sin(angle))

        # Short labels are readable; full IDs remain in hover and customdata.
        if pid.startswith("621") and len(pid) > 15:
            label = f"{pid[:6]}…{pid[-4:]}"
        else:
            label = pid if len(pid) <= 15 else f"{pid[:7]}…{pid[-5:]}"
        labels.append(label)
        custom.append([pid, str(_uri)])

    edge_x, edge_y = [], []
    for x, y in zip(xs, ys):
        edge_x.extend([0, x, None])
        edge_y.extend([0, y, None])

    fig.add_trace(go.Scatter(
        x=edge_x, y=edge_y,
        mode="lines",
        line=dict(color="rgba(105,125,150,0.34)", width=1.25),
        hoverinfo="skip",
        showlegend=False,
    ))

    fig.add_trace(go.Scatter(
        x=xs, y=ys,
        mode="markers+text",
        text=labels,
        textposition="top center",
        textfont=dict(size=10, color="#26364b", family="Arial"),
        customdata=custom,
        marker=dict(
            size=25,
            color="#8064cf",
            line=dict(color="#ffffff", width=2),
            opacity=0.98,
        ),
        hovertemplate=(
            "<b>Participant</b><br>"
            "ID: %{customdata[0]}<br>"
            "Click to open this participant's ontology graph"
            "<extra></extra>"
        ),
        showlegend=False,
    ))

    daily_count = len(set(g.subjects(kg.RDF.type, kg.NOES.DailyActivity)))
    hourly_count = len(set(g.subjects(kg.RDF.type, kg.NOES.HourlyActivity)))

    fig.add_trace(go.Scatter(
        x=[0], y=[0],
        mode="markers+text",
        text=[f"LifeSnaps Gold<br>{daily_count:,} daily<br>{hourly_count:,} hourly"],
        textposition="middle center",
        textfont=dict(size=13, color="#ffffff", family="Arial"),
        marker=dict(
            size=112,
            color="#e76f3c",
            line=dict(color="#a83b1d", width=3),
            symbol="circle",
        ),
        hovertemplate=(
            "<b>LifeSnaps Gold Dataset</b><br>"
            f"Participants: {n:,}<br>"
            f"Daily activities: {daily_count:,}<br>"
            f"Hourly activities: {hourly_count:,}"
            "<extra></extra>"
        ),
        showlegend=False,
    ))

    extent = radius + 1.8
    fig.update_layout(
        height=850,
        autosize=True,
        margin=dict(l=75, r=75, t=65, b=65),
        paper_bgcolor="#f8fafc",
        plot_bgcolor="#f8fafc",
        clickmode="event+select",
        dragmode="pan",
        showlegend=False,
        hoverlabel=dict(
            bgcolor="#172033",
            font=dict(color="#ffffff", size=13),
        ),
        xaxis=dict(
            visible=False,
            range=[-extent, extent],
            fixedrange=False,
            zeroline=False,
        ),
        yaxis=dict(
            visible=False,
            range=[-extent, extent],
            fixedrange=False,
            scaleanchor="x",
            scaleratio=1,
            zeroline=False,
        ),
    )
    return fig


def _compact_value(value) -> str:
    """Shorten QUDT/unit URIs for readable node labels."""
    text = str(value)
    if text.startswith(("http://", "https://")):
        tail = text.rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1]
        return tail.replace("-", " ")
    return text


# ---------------------------------------------------------------------------
# Participant-specific RDF graph
# ---------------------------------------------------------------------------

def _participant_ontology_html(
    g: kg.Graph,
    participant_id: str,
    max_days: int = 3,
    activity_mode: str = "Both",
    height: str = "680px",
):
    """Build a PyVis ego graph from the selected participant's actual RDF triples."""
    from pyvis.network import Network

    p = _participant_uri(g, participant_id)

    net = Network(
        height=height,
        width="100%",
        directed=True,
        bgcolor="#0b1220",
        font_color="#e5e7eb",
        cdn_resources="in_line",
    )

    net.set_options("""
    {
      "physics": {
        "enabled": true,
        "solver": "barnesHut",
        "barnesHut": {
          "gravitationalConstant": -4200,
          "centralGravity": 0.12,
          "springLength": 245,
          "springConstant": 0.025,
          "damping": 0.35,
          "avoidOverlap": 1
        },
        "minVelocity": 0.75,
        "stabilization": {"enabled": true, "iterations": 500}
      },
      "interaction": {
        "hover": true,
        "navigationButtons": false,
        "keyboard": false,
        "dragView": true,
        "zoomView": true,
        "tooltipDelay": 100
      },
      "edges": {
        "smooth": {"type": "dynamic"},
        "font": {"size": 10, "color": "#e2e8f0", "background": "rgba(15,23,42,0.88)"},
        "arrows": {"to": {"enabled": true, "scaleFactor": 0.7}
        }
      },
      "nodes": {"font": {"size": 11, "face": "Arial"}, "scaling": {"min": 12, "max": 28}}
    }
    """)

    colors = {
        "participant": "#8064cf",
        "daily": "#25a86b",
        "hourly": "#3398db",
        "date": "#f0a52b",
        "measurement": "#9aa5b1",
        "status": "#f8d7da",
    }

    if p is None:
        missing_id = f"missing-participant-{participant_id}"
        net.add_node(
            missing_id,
            label=f"Participant not found\n{participant_id}",
            title="No RDF individual has this participantId literal.",
            color=colors["status"],
            shape="box",
            size=30,
        )
        return net.generate_html(), 0, 0

    # Keep the selected participant fixed at the centre.
    net.add_node(
        str(p),
        label=f"Participant\\n{participant_id}",
        title=f"Participant URI: {p}",
        color=colors["participant"],
        size=42,
        shape="dot",
        borderWidth=3,
        x=0,
        y=0,
        fixed={"x": True, "y": True},
        physics=False,
        font={"size": 16, "face": "Arial", "bold": True},
    )

    activities = []
    if activity_mode in ("Daily", "Both"):
        activities.extend(
            ("DailyActivity", act)
            for act in g.objects(p, kg.NOES.hasDailyActivity)
        )
    if activity_mode in ("Hourly", "Both"):
        activities.extend(
            ("HourlyActivity", act)
            for act in g.objects(p, kg.NOES.hasHourlyActivity)
        )

    # Determine dates first, then keep the most recent N dates.
    activity_dates = {}
    for kind, act in activities:
        date_node, date_text = _date_for_activity(g, act)
        activity_dates[act] = (date_node, date_text)

    known_dates = sorted(
        {date_text for _node, date_text in activity_dates.values()
         if date_text != "Unknown date"},
        reverse=True,
    )
    keep_dates = set(known_dates[:max(1, int(max_days))])

    selected_activities = []
    for kind, act in activities:
        date_node, date_text = activity_dates[act]
        if date_text in keep_dates or date_text == "Unknown date":
            selected_activities.append((kind, act))

    added_dates = set()
    measurement_count = 0

    for kind, act in sorted(selected_activities, key=lambda item: str(item[1])):
        is_daily = kind == "DailyActivity"
        activity_color = colors["daily"] if is_daily else colors["hourly"]
        date_node, date_text = activity_dates[act]

        label = f"{kind}\n{date_text}"
        hour = g.value(act, kg.NOES.hourOfDay)
        if hour is not None:
            label += f"\nHour {hour}"

        net.add_node(
            str(act),
            label=label,
            title=f"{kind}\\nDate: {date_text}\\nActivity URI: {act}",
            color=activity_color,
            size=24,
            shape="dot",
            font={"size": 11, "face": "Arial"},
        )

        relation = (
            kg.NOES.hasDailyActivity if is_daily
            else kg.NOES.hasHourlyActivity
        )
        net.add_edge(str(p), str(act), label=kg._short(relation))

        if date_node is not None:
            if str(date_node) not in added_dates:
                net.add_node(
                    str(date_node),
                    label=f"TimeRecord\n{date_text}",
                    title=f"TimeRecord URI: {date_node}",
                    color=colors["date"],
                    shape="box",
                    size=20,
                )
                added_dates.add(str(date_node))
            net.add_edge(str(act), str(date_node), label="recordedAt")

        # Dataset nodes and belongsToDataset edges are hidden in this view.

        # Every measurement linked to the activity is represented.
        for measurement in g.objects(act, kg.NOES.hasMeasurement):
            types = sorted(
                (t for t in g.objects(measurement, kg.RDF.type)),
                key=lambda value: kg._short(value),
            )
            type_name = (
                kg._short(types[0]) if types else "Measurement"
            )

            value_pairs = []
            for predicate, value in g.predicate_objects(measurement):
                if predicate in (kg.RDF.type, kg.NOES.qualityStatus):
                    continue
                predicate_name = kg._short(predicate)
                value_pairs.append(
                    f"{predicate_name}: {_compact_value(value)}"
                )

            full_value_text = "\\n".join(value_pairs) or type_name
            compact_type = type_name.replace("Measurement", "")
            compact_value = value_pairs[0].split(": ", 1)[-1] if value_pairs else ""
            visible_label = compact_type
            if compact_value:
                visible_label += f"\\n{compact_value[:24]}"

            net.add_node(
                str(measurement),
                label=visible_label,
                title=f"{type_name}\\n{full_value_text}\\nURI: {measurement}",
                color=colors["measurement"],
                shape="ellipse",
                size=17,
                margin=10,
                font={"size": 10, "face": "Arial"},
            )
            net.add_edge(
                str(act), str(measurement), label="hasMeasurement"
            )
            measurement_count += 1

    if not selected_activities:
        status_id = f"{p}/no-linked-activities"
        net.add_node(
            status_id,
            label="No linked activities\nfor this filter",
            title="The participant exists, but no matching activity nodes were found.",
            color=colors["status"],
            shape="box",
            size=25,
        )
        net.add_edge(str(p), status_id, label="status")

    return (
        net.generate_html(),
        len(selected_activities),
        measurement_count,
    )


# ---------------------------------------------------------------------------
# Main Streamlit tab
# ---------------------------------------------------------------------------

def render_rdf_tab(
    daily_df: pd.DataFrame,
    hourly_df: pd.DataFrame,
) -> None:
    st.subheader("NOESIS — RDF Knowledge Graph (ontology)")
    st.caption(
        "Explore all LifeSnaps Gold records, select a participant, and inspect a filtered view of "
        "their actual Participant → Daily/Hourly Activity → TimeRecord / Measurement "
        "relationships."
    )

    build_status = st.status(
        "Loading the complete LifeSnaps RDF knowledge graph…",
        expanded=True,
    )
    build_progress = st.progress(0, text="Checking the RDF cache…")

    def _report_build_progress(fraction: float, message: str) -> None:
        build_progress.progress(
            min(max(float(fraction), 0.0), 1.0),
            text=message,
        )
        build_status.update(label=message)

    try:
        g = kg.shared_graph(
            daily_df,
            hourly_df,
            progress_callback=_report_build_progress,
        )
        build_status.update(
            label=f"RDF graph loaded: {len(g):,} triples",
            state="complete",
            expanded=False,
        )
        build_progress.empty()
    except Exception as exc:
        build_status.update(label="RDF graph loading failed", state="error")
        st.exception(exc)
        st.stop()

    ontology = kg.load_ontology()
    participant_rows = _participant_rows(g)
    ids = [pid for pid, _uri in participant_rows]

    daily_count = len(set(g.subjects(kg.RDF.type, kg.NOES.DailyActivity)))
    hourly_count = len(set(g.subjects(kg.RDF.type, kg.NOES.HourlyActivity)))

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("RDF triples", f"{len(g):,}")
    c2.metric("Ontology triples", f"{len(ontology):,}")
    c3.metric("Participants", f"{len(ids):,}")
    c4.metric("Activities", f"{daily_count + hourly_count:,}")

    t_onto, t_graph, t_sparql, t_integrity = st.tabs(
        [
            "1️⃣ Ontology",
            "2️⃣ Graph",
            "3️⃣ SPARQL",
            "4️⃣ Duplicates & conflicts",
        ]
    )

    with t_onto:
        st.markdown("**NOESIS ontology classes and subclass hierarchy**")
        hierarchy = kg.class_hierarchy(g)
        if hierarchy.empty:
            st.info("No subclass relationships were found in the loaded graph.")
        else:
            st.dataframe(
                hierarchy,
                use_container_width=True,
                hide_index=True,
            )

        with st.expander("Show RDF Turtle excerpt"):
            sample = kg.bind_prefixes(kg.Graph())
            for triple in g:
                if str(triple[0]).startswith(str(kg.DATA)):
                    sample.add(triple)
                if len(sample) >= 50:
                    break
            st.code(
                sample.serialize(format="turtle"),
                language="turtle",
            )

    with t_graph:
        if not ids:
            st.info("No participants were found in the RDF graph.")
        else:
            st.markdown("### 1. Complete dataset overview")
            st.caption(
                "All participants and all daily/hourly records are loaded. Click a purple participant node. The participant selection "
                "and the detailed ontology graph below will update."
            )

            # Use Streamlit's native Plotly selection event rather than the
            # third-party streamlit-plotly-events component. Native selection
            # is returned in the same rerun and avoids the lost-click issue.
            fig = _overview_figure(g, participant_rows)
            chart_state = st.plotly_chart(
                fig,
                key="noesis_participant_overview_native_v3",
                use_container_width=True,
                on_select="rerun",
                selection_mode="points",
            )

            selection_key = "noesis_selected_rdf_pid_select"
            current_pid = st.session_state.get(
                "noesis_selected_rdf_pid",
                "DEMO_NOESIS_001" if "DEMO_NOESIS_001" in ids else ids[0],
            )
            if current_pid not in ids:
                current_pid = ids[0]

            # A selected Plotly point carries curve_number and point_index.
            # Trace 1 contains only participant markers; trace 0 is lines and
            # trace 2 is the central dataset node.
            try:
                selected_points = chart_state.selection.points or []
            except Exception:
                selected_points = []

            if selected_points:
                point = selected_points[-1]
                # Streamlit's native Plotly selection uses snake_case keys.
                # Keep camelCase fallbacks for compatibility with older event
                # payloads and use customdata as the most reliable participant ID.
                curve_number = point.get("curve_number", point.get("curveNumber"))
                point_index = point.get("point_index", point.get("pointIndex"))
                custom = point.get("customdata")

                if curve_number in (1, "1"):
                    clicked_pid = None
                    if isinstance(custom, (list, tuple)) and custom:
                        clicked_pid = str(custom[0])
                    elif isinstance(custom, str):
                        clicked_pid = custom

                    if clicked_pid in ids:
                        current_pid = clicked_pid
                    elif point_index is not None:
                        try:
                            index = int(point_index)
                        except (TypeError, ValueError):
                            index = -1
                        if 0 <= index < len(participant_rows):
                            current_pid = participant_rows[index][0]

                    st.session_state["noesis_selected_rdf_pid"] = current_pid

            # Temporary diagnostics: expand this after clicking a purple node
            # to see exactly what Streamlit received from Plotly.
            with st.expander("Debug participant-node click", expanded=False):
                st.write("Selection payload:", selected_points)
                st.write("Current participant:", current_pid)

            # Set widget state BEFORE instantiating the selectbox.
            if st.session_state.get(selection_key) != current_pid:
                st.session_state[selection_key] = current_pid
            elif st.session_state.get(selection_key) not in ids:
                st.session_state[selection_key] = ids[0]

            st.markdown("### 2. Participant ontology graph")
            selected_pid = st.selectbox(
                "Selected participant (click a purple node above or choose here)",
                options=ids,
                key=selection_key,
            )
            st.session_state["noesis_selected_rdf_pid"] = selected_pid

            # Explicit action fallback also forces a rerun and graph refresh.
            if st.button(
                "Load selected participant ontology",
                type="primary",
                key="noesis_load_participant_graph_v3",
            ):
                st.session_state["noesis_selected_rdf_pid"] = selected_pid
                st.rerun()
            st.session_state["noesis_selected_rdf_pid"] = selected_pid

            mode = st.radio(
                "Activity relationships",
                options=["Both", "Daily", "Hourly"],
                horizontal=True,
                index=0,
                key="noesis_rdf_activity_mode_v2",
            )
            max_days = st.slider(
                "Number of recent days shown (filter; full data remains in RDF)",
                min_value=1,
                max_value=30,
                value=3,
                key="noesis_rdf_participant_days_v2",
            )

            html_graph, activity_n, measurement_n = (
                _participant_ontology_html(
                    g,
                    selected_pid,
                    max_days=max_days,
                    activity_mode=mode,
                )
            )

            participant_uri = _participant_uri(g, selected_pid)
            total_daily = (
                len(set(g.objects(participant_uri, kg.NOES.hasDailyActivity)))
                if participant_uri is not None else 0
            )
            total_hourly = (
                len(set(g.objects(participant_uri, kg.NOES.hasHourlyActivity)))
                if participant_uri is not None else 0
            )

            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Participant", selected_pid)
            m2.metric("Total daily records", f"{total_daily:,}")
            m3.metric("Total hourly records", f"{total_hourly:,}")
            m4.metric("Activities displayed", f"{activity_n:,}")
            m5.metric("Measurement nodes", f"{measurement_n:,}")

            components.html(
                html_graph,
                height=700,
                scrolling=False,
            )
            st.caption(
                "Dark navy graph canvas · Purple = Participant · green = DailyActivity · blue = "
                "HourlyActivity · yellow = TimeRecord · "
                "grey = Measurement. Labels are shortened; hover for full values and RDF URIs "
                "and values."
            )

            # A table is a reliable, readable companion to the graph.
            with st.expander("View this participant's linked activity triples"):
                p_uri = _participant_uri(g, selected_pid)
                rows = []
                if p_uri is not None:
                    predicates = [
                        (kg.NOES.hasDailyActivity, "DailyActivity"),
                        (kg.NOES.hasHourlyActivity, "HourlyActivity"),
                    ]
                    for predicate, kind in predicates:
                        for act in g.objects(p_uri, predicate):
                            date_node, date_text = _date_for_activity(g, act)
                            row = {
                                "Activity type": kind,
                                "Date": date_text,
                                "Activity URI": str(act),
                                "Measurements": len(
                                    set(g.objects(act, kg.NOES.hasMeasurement))
                                ),
                            }
                            hour = g.value(act, kg.NOES.hourOfDay)
                            if hour is not None:
                                row["Hour"] = int(hour)
                            rows.append(row)

                if rows:
                    st.dataframe(
                        pd.DataFrame(rows).sort_values(
                            ["Date", "Activity type"],
                            ascending=[False, True],
                        ),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.info("No activity records are linked to this participant.")

    with t_sparql:
        label = st.selectbox(
            "Preset query",
            list(kg.PRESET_QUERIES),
            key="rdf_preset_v2",
        )
        description, query = kg.PRESET_QUERIES[label]
        st.info(description)
        query_text = st.text_area(
            "SPARQL (editable)",
            query,
            height=220,
            key=f"rdf_query_{label}",
        )
        if st.button("Run SPARQL query", type="primary", key="rdf_run_v2"):
            try:
                result = kg.sparql(g, query_text)
                st.dataframe(
                    result,
                    use_container_width=True,
                    hide_index=True,
                )
            except Exception as exc:
                st.error(f"Invalid SPARQL query: {exc}")

    with t_integrity:
        st.markdown(
            "**Scenario:** identical observations use the same business-key "
            "URI; conflicting values are checked on a copy of the graph."
        )

        if "id" not in daily_df.columns or "steps" not in daily_df.columns:
            st.warning("Daily Gold data must contain 'id' and 'steps' columns.")
        else:
            candidates = daily_df.dropna(subset=["steps"])
            candidate_ids = sorted(
                candidates["id"].astype(str).unique().tolist()
            )

            if not candidate_ids:
                st.info(
                    "No daily records with step values are available for this test."
                )
            else:
                test_pid = st.selectbox(
                    "Test participant",
                    candidate_ids,
                    key="rdf_demo_pid_v2",
                )
                row = candidates[
                    candidates["id"].astype(str) == test_pid
                ].iloc[0].to_dict()

                if st.button(
                    "▶ Run duplicates / conflict demo",
                    type="primary",
                    key="rdf_overlap_v2",
                ):
                    try:
                        result = kg.overlap_demo(g, row)
                        left, right = st.columns(2)
                        left.metric(
                            "Rows after 2 loads",
                            result["flat_rows"],
                        )
                        left.error(
                            f"{result['flat_duplicates']} duplicated row(s) "
                            "to clean in a flat table"
                        )
                        right.metric(
                            "New triples on first load",
                            result["triples_after_first_load"],
                        )
                        right.metric(
                            "New triples on identical load",
                            result["triples_after_duplicate_load"],
                        )
                        right.success(
                            "Duplicate absorbed: same business-key URI, "
                            "same RDF triples."
                        )

                        st.markdown("**Third source: conflicting step value**")
                        st.code(result["conflict_uri"])
                        if result["conforms"]:
                            st.success("No SHACL violation.")
                        else:
                            st.warning("SHACL detected conflicting values.")
                            st.dataframe(
                                result["violations"],
                                use_container_width=True,
                                hide_index=True,
                            )
                    except Exception as exc:
                        st.error(f"Demo failed: {exc}")

                st.divider()
                if st.button(
                    "Validate whole graph (SHACL)",
                    key="rdf_validate_v2",
                ):
                    try:
                        conforms, violations = kg.validate(g)
                        if conforms:
                            st.success(
                                "The graph conforms to the SHACL shapes."
                            )
                        else:
                            st.warning("SHACL validation found violations.")
                            st.dataframe(
                                violations,
                                use_container_width=True,
                                hide_index=True,
                            )
                    except Exception as exc:
                        st.error(f"SHACL validation failed: {exc}")