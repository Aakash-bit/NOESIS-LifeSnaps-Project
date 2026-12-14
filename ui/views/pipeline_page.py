import pandas as pd
import streamlit as st

from noesis import importer, lifesnaps
from ui import components as ui
from ui.data import current_dataset

dataset = current_dataset()


def run_with_status(label: str, steps) -> None:
    with st.status(label, expanded=True) as status:
        lines = {}

        def progress(index, step, state):
            if state == "running":
                lines[index] = st.empty()
                lines[index].write(f"Running: {step}")
            else:
                lines[index].write(f"{'Done' if state == 'done' else 'Failed'}: {step}")

        result = lifesnaps.run_steps(steps, progress)
        run = result.get("graph", result) if steps == [lifesnaps.GRAPH_STEP] else result
        status.update(label="Finished" if run["ok"] else "Stopped on an error",
                      state="complete" if run["ok"] else "error", expanded=not run["ok"])


@st.dialog("Run the pipeline")
def run_pipeline_dialog() -> None:
    st.write("This runs the team scripts again, from the raw CSV files to the Gold tables, and rewrites the "
             "files in data/bronze, data/silver and data/gold.")
    st.caption("The knowledge graph is not rebuilt by this step. Use Rebuild graph after it if Gold changed.")
    if st.button("Run pipeline", type="primary", width="stretch"):
        run_with_status("Running the pipeline", lifesnaps.STEPS)
        st.session_state["pipe_done"] = True
    if st.session_state.pop("pipe_done", False) and st.button("Close", width="stretch"):
        st.rerun()


@st.dialog("Rebuild the knowledge graph")
def rebuild_graph_dialog() -> None:
    st.write("This rebuilds knowledge_graph/data.nt from the Gold tables. The whole graph is held in memory "
             "while it is built, so it needs a lot of RAM and can take several minutes.")
    st.caption("Test records added from the Data page are not part of the rebuilt graph.")
    if st.button("Rebuild graph", type="primary", width="stretch"):
        run_with_status("Rebuilding the graph", [lifesnaps.GRAPH_STEP])
        st.session_state["graph_done"] = True
    if st.session_state.pop("graph_done", False) and st.button("Close", width="stretch"):
        st.rerun()


def builtin_stages() -> list[dict]:
    layers = {layer["name"]: layer for layer in lifesnaps.layer_status()}
    quality = lifesnaps.quality_summary()
    stages = []
    for name in ("Raw files", "Bronze", "Silver", "Gold"):
        layer = layers[name]
        rows = []
        for kind in ("daily", "hourly"):
            shape = layer[kind]
            rows.append((f"{kind.capitalize()} rows", "Missing" if shape is None else f"{shape[0]:,}"))
        if name == "Gold" and layer["daily"] and layer["hourly"]:
            rows.append(("Columns", f"{layer['daily'][1]} and {layer['hourly'][1]}"))
        stage = {"name": name, "role": layer["role"], "rows": rows,
                 "time": f"Written {ui.when(layer['modified'])}" if layer["modified"] else None}
        if name == "Silver" and quality is not None and layers["Bronze"]["hourly"] and layer["hourly"]:
            removed = layers["Bronze"]["hourly"][0] - layer["hourly"][0]
            conflicting = int(quality["conflicting_rows"].sum())
            stage["note"] = f"{removed:,} duplicate rows removed, {conflicting:,} conflicting rows flagged"
        stages.append(stage)
    graph = layers["Knowledge graph"]
    stages.append({"name": "Knowledge graph", "role": graph["role"],
                   "rows": [("Triples", ui.number(graph["triples"])), ("Activities", ui.number(graph["activities"]))],
                   "time": f"Written {ui.when(graph['modified'])}" if graph["modified"] else None})
    return stages


def builtin_page() -> None:
    actions = ui.page_header("Pipeline", "How LifeSnaps moves from the original files to the knowledge graph.")
    with actions:
        _, rebuild, run = st.columns([0.6, 1, 1])
        if rebuild.button("Rebuild graph", width="stretch", icon=":material/hub:"):
            rebuild_graph_dialog()
        if run.button("Run pipeline", type="primary", width="stretch", icon=":material/play_arrow:"):
            run_pipeline_dialog()

    last = lifesnaps.last_run()
    stages = builtin_stages()
    if last and last.get("steps"):
        failed = [s for s in last["steps"] if s["status"] == "failed"]
        tone, title = ("error", "Last run failed") if failed else ("success", "Last run completed")
        note = (f"{ui.when(last['finished_at'])}. {len(last['steps'])} steps"
                + (f", stopped at {failed[0]['label'].lower()}." if failed else ", no errors."))
    else:
        latest = max((s["time"] for s in stages if s.get("time")), default=None)
        tone, title = "neutral", "No run from this app yet"
        gold_time = lifesnaps.layer_status()[3]["modified"]
        note = "The files below were produced by the team scripts." + (
            f" Gold files written {ui.when(gold_time)}." if gold_time else "")
    ui.show_badge(title, tone, note)
    ui.layer_track(stages)

    left, right = st.columns([1.15, 1], gap="medium")
    with left, ui.card("quality"):
        ui.card_title("Quality checks", "From data/gold/data_quality_summary.csv, written by the Silver step.")
        quality = lifesnaps.quality_summary()
        if quality is None:
            st.info("The quality summary has not been written yet. Run the pipeline to create it.")
        else:
            table = pd.DataFrame({
                "Table": quality["dataset"].str.split("_").str[0].str.capitalize(),
                "Rows": quality["row_count"], "Valid": quality["quality_valid_rows"],
                "To review": quality["duplicate_review_rows"], "Conflicting": quality["conflicting_rows"],
                "Missing cells": quality["missing_cells"]})
            numbers = list(table.columns[1:])
            table[numbers] = table[numbers].map(lambda v: f"{v:,}")
            st.dataframe(table, hide_index=True, width="stretch", column_config={
                c: st.column_config.TextColumn(c, alignment="right") for c in numbers})
            st.caption("To review: duplicate keys kept with a flag. Conflicting: same participant and time "
                       "with different values. Missing cells are counted over every Silver column.")
    with right, ui.card("runlog"):
        ui.card_title("Run log", "Steps run by the Run pipeline button, in order. Scripts 01 to 09 in scripts/.")
        done = {s["script"]: s for s in (last or {}).get("steps", [])}
        rows = []
        for index, (script, label) in enumerate(lifesnaps.STEPS, start=1):
            step = done.get(script)
            rows.append({"Step": f"{index}. {label}",
                         "Status": {"done": "Done", "failed": "Failed"}.get(step["status"]) if step else "Not run",
                         "Time": f"{step['duration_s']} s" if step else ""})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
            "Step": st.column_config.TextColumn("Step", width=250),
            "Status": st.column_config.TextColumn("Status", width=80),
            "Time": st.column_config.TextColumn("Time", width=70, alignment="right")})
        for step in done.values():
            if step["status"] == "failed":
                st.error(f"{step['script']} failed. Last lines of its log:\n\n" + "\n".join(step["tail"]))


def imported_page() -> None:
    meta = dataset.meta
    actions = ui.page_header("Pipeline", f"How {dataset.name} moves from {meta['source_file']} to the knowledge graph.")
    with actions:
        _, run = st.columns([1.2, 1])
        rerun = run.button("Run again", type="primary", width="stretch", icon=":material/play_arrow:")
    if rerun:
        with st.status("Running the pipeline", expanded=True) as status:
            meta = importer.rerun(dataset.folder, progress=lambda stage, detail: st.write(f"**{stage}**: {detail}"))
            status.update(label=f"Pipeline finished in {meta['last_run']['duration_s']} s", state="complete",
                          expanded=False)
    last = meta["last_run"]
    ui.show_badge("Last run completed", "success",
                  f"{ui.when(last['finished_at'])}, in {last['duration_s']} s. Five layers, no errors.")
    ui.layer_track([{"name": s["name"], "role": s["role"], "note": s.get("note"),
                     "rows": [(label, ui.number(value)) for label, value in s["counts"]]} for s in last["stages"]])
    left, right = st.columns([1, 1.15], gap="medium")
    checks = last["checks"]
    with left, ui.card("quality"):
        ui.card_title("Quality checks", "What the Silver step found in the file.")
        table = pd.DataFrame([
            ("Exact duplicates removed", checks["exact_duplicates_removed"], "Same values on every mapped column"),
            ("Conflicting rows flagged", checks["conflicting_rows"], "Same participant and time, other values"),
            ("Invalid time values", checks["invalid_time"], "Kept in Silver, left out of Gold"),
            ("Rows without participant", checks["missing_participant"], "Kept in Silver, left out of Gold"),
            ("Text in numeric columns", checks["invalid_numbers"], "Stored as empty values"),
            ("Missing cells", checks["missing_cells"], "Empty measurement cells in Silver"),
        ], columns=["Check", "Rows", "Meaning"])
        table["Rows"] = table["Rows"].map(lambda v: f"{v:,}")
        st.dataframe(table, hide_index=True, width="stretch",
                     column_config={"Rows": st.column_config.TextColumn("Rows", alignment="right")})
    with right, ui.card("mapping"):
        ui.card_title("Column mapping", "Chosen in step 2 of the import.")
        mapping = pd.DataFrame(meta["mapping"]).rename(columns=str.capitalize)
        st.dataframe(mapping[["Column", "Role", "Unit", "Type"]], hide_index=True, width="stretch",
                     height=ui.table_height(len(mapping), 380))


if dataset.builtin:
    builtin_page()
else:
    imported_page()
