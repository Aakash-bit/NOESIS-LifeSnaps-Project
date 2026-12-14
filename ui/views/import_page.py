from html import escape
from io import BytesIO
from pathlib import Path

import pandas as pd
import streamlit as st

from noesis import importer
from ui import components as ui

STATE_KEYS = ("imp_step", "imp_name", "imp_bytes", "imp_frame", "imp_profile", "imp_time_label",
              "imp_dataset_name", "imp_source", "imp_result", "imp_mapping")


def reset() -> None:
    for key in STATE_KEYS:
        st.session_state.pop(key, None)
    st.session_state["imp_upload_key"] = st.session_state.get("imp_upload_key", 0) + 1


def go(step: int) -> None:
    if st.session_state.get("imp_step") == 2 and "imp_mapping" in st.session_state:
        st.session_state["imp_profile"] = st.session_state["imp_mapping"]
        st.session_state.pop("imp_editor", None)
    st.session_state["imp_step"] = step


def counted(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def steps_detail(step: int) -> list[tuple[str, str]]:
    frame = st.session_state.get("imp_frame")
    uploaded = (f"{st.session_state['imp_name']}, {len(frame):,} rows, {frame.shape[1]} columns"
                if frame is not None else "Choose a CSV file")
    mapping = st.session_state.get("imp_mapping")
    mapped = "Give each column a role"
    if mapping is not None:
        roles = mapping["Role"].value_counts()
        mapped = (f"{counted(roles.get('Measurement', 0), 'measurement')}, "
                  f"{counted(roles.get('Participant attribute', 0), 'attribute')}")
    return [("Upload file", uploaded), ("Map columns", mapped),
            ("Run pipeline", "Raw, Bronze, Silver, Gold, graph")]


def load_upload(upload) -> None:
    raw = upload.getvalue()
    try:
        frame = importer.read_csv(BytesIO(raw))
    except Exception as exc:
        st.error(f"This file could not be read as CSV: {exc}")
        return
    if frame.empty:
        st.error("This file has column names but no rows.")
        return
    profile, time_label = importer.profile(frame)
    st.session_state.update(imp_name=upload.name, imp_bytes=raw, imp_frame=frame, imp_profile=profile,
                            imp_time_label=time_label, imp_mapping=profile,
                            imp_dataset_name=Path(upload.name).stem.replace("_", " ").strip().capitalize(),
                            imp_source="")
    st.session_state.pop("imp_editor", None)


def step_upload() -> None:
    with ui.card("upload"):
        ui.card_title("Choose a file", "One CSV file with one row per participant and time point. "
                                       "The first line must hold the column names.")
        upload = st.file_uploader("CSV file", type=["csv"], label_visibility="collapsed",
                                  key=f"imp_file_{st.session_state.get('imp_upload_key', 0)}")
        if upload is not None and st.session_state.get("imp_name") != upload.name:
            load_upload(upload)
        if "imp_frame" in st.session_state:
            frame = st.session_state["imp_frame"]
            st.html(f'<p class="nx-muted">{escape(st.session_state["imp_name"])}: {len(frame):,} rows and '
                    f'{frame.shape[1]} columns. First rows:</p>')
            st.dataframe(frame.head(8), hide_index=True, width="stretch")
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.html('<p class="nx-muted">Step 1 of 3</p>')
    right.button("Continue to mapping", type="primary", width="stretch", on_click=go, args=(2,),
                 disabled="imp_frame" not in st.session_state)


def readable(value) -> str:
    if pd.isna(value) or str(value).strip() == "":
        return "empty"
    text = str(value).strip()
    number = pd.to_numeric(text, errors="coerce")
    if pd.notna(number) and "." in text and len(text.split(".")[1]) > 3:
        return f"{number:,.2f}"
    return text


def first_row_preview(frame: pd.DataFrame, mapping: pd.DataFrame, time_label: str) -> list[tuple[str, str]]:
    row = frame.iloc[0]
    rows = []
    roles = mapping.set_index("Column")
    for column, info in roles.iterrows():
        value = readable(row[column])
        if info["Role"] == "Participant ID":
            rows.insert(0, ("Participant", value))
        elif info["Role"] == "Time":
            rows.append(("Day" if time_label == "Day number" else "Time", value))
        elif info["Role"] == "Participant attribute":
            rows.append((column, value))
    for column, info in roles.iterrows():
        if info["Role"] == "Measurement":
            unit = (info["Unit"] or "").strip()
            rows.append((column, f"{readable(row[column])} {unit}".strip()))
    rows.append(("Provenance", f"{st.session_state['imp_name']}, row 1"))
    return rows


def step_mapping() -> None:
    frame = st.session_state["imp_frame"]
    main, side = st.columns([2, 1], gap="medium")
    with main:
        with ui.card("mapping"):
            mapping = st.session_state["imp_mapping"]
            errors = importer.validate_mapping(mapping, st.session_state["imp_time_label"])
            head, status = st.columns([3, 2], vertical_alignment="center")
            with head:
                ui.card_title("Columns", "Tell NOESIS what each column holds. Suggestions come from the "
                                         "column names and values.")
            with status:
                if errors:
                    ui.show_badge("Roles to fix", "warning")
                else:
                    ui.show_badge("Required roles set", "success")
            edited = st.data_editor(
                st.session_state["imp_profile"], hide_index=True, width="stretch",
                key="imp_editor", height=ui.table_height(len(frame.columns), 560),
                column_order=["Column", "Example values", "Role", "Unit", "Type"],
                disabled=["Column", "Example values", "Type"],
                column_config={
                    "Column": st.column_config.TextColumn("Column", width=160),
                    "Example values": st.column_config.TextColumn("Example values", width=170),
                    "Role": st.column_config.SelectboxColumn("Role", options=importer.ROLES, required=True,
                                                             width=165),
                    "Unit": st.column_config.TextColumn("Unit", width=64, max_chars=16),
                    "Type": st.column_config.TextColumn("Type", width=82),
                })
            st.session_state["imp_mapping"] = edited
            for error in importer.validate_mapping(edited, st.session_state["imp_time_label"]):
                st.warning(error, icon=":material/error:")
    with side:
        with ui.card("details"):
            ui.card_title("Dataset details")
            st.text_input("Name", key="imp_dataset_name")
            st.text_input("Source", key="imp_source", placeholder="Study, organisation or link")
            st.segmented_control("Time axis", list(importer.TIME_KINDS), key="imp_time_label",
                                 selection_mode="single")
            notes = {"Date": "Records are placed on calendar days.",
                     "Date and time": "Records keep their full timestamp.",
                     "Day number": "Records are counted in days from a study event, such as day 0."}
            st.caption(notes.get(st.session_state.get("imp_time_label"), ""))
        with ui.card("preview"):
            ui.card_title("First row in the graph", "How row 1 of the file will be stored.")
            ui.key_values(first_row_preview(frame, st.session_state["imp_mapping"],
                                            st.session_state.get("imp_time_label") or "Date"))
    left, back, forward = st.columns([4, 1, 1.4], vertical_alignment="center")
    left.html('<p class="nx-muted">Step 2 of 3</p>')
    back.button("Back", width="stretch", on_click=go, args=(1,))
    ready = (not importer.validate_mapping(st.session_state["imp_mapping"], st.session_state.get("imp_time_label") or "")
             and st.session_state.get("imp_dataset_name", "").strip())
    forward.button("Continue to pipeline", type="primary", width="stretch", on_click=go, args=(3,),
                   disabled=not ready)


def run() -> None:
    mapping = st.session_state["imp_mapping"]
    with st.status("Running the pipeline", expanded=True) as status:
        def progress(stage, detail):
            st.write(f"**{stage}**: {detail}")

        try:
            meta = importer.import_dataset(
                st.session_state["imp_frame"], st.session_state["imp_bytes"], st.session_state["imp_name"],
                st.session_state["imp_dataset_name"], st.session_state.get("imp_source", ""), mapping,
                st.session_state["imp_time_label"], progress=progress)
        except Exception as exc:
            status.update(label="The pipeline stopped", state="error")
            st.error(f"{type(exc).__name__}: {exc}")
            return
        status.update(label=f"Pipeline finished in {meta['last_run']['duration_s']} s", state="complete",
                      expanded=False)
    st.session_state["imp_result"] = meta


def stage_cards(meta: dict) -> list[dict]:
    return [{"name": s["name"], "role": s["role"], "note": s.get("note"),
             "rows": [(label, ui.number(value)) for label, value in s["counts"]]}
            for s in meta["last_run"]["stages"]]


def open_dataset(slug: str) -> None:
    reset()
    st.session_state["dataset_next"] = slug


def step_run() -> None:
    mapping = st.session_state["imp_mapping"]
    result = st.session_state.get("imp_result")
    if result is None:
        with ui.card("summary"):
            ui.card_title("Ready to run", "NOESIS will keep the original file and build every layer from it.")
            role = lambda name: ", ".join(mapping.loc[mapping["Role"] == name, "Column"]) or "None"
            ui.key_values([
                ("Dataset", st.session_state["imp_dataset_name"]),
                ("File", f"{st.session_state['imp_name']} ({len(st.session_state['imp_frame']):,} rows)"),
                ("Participant ID", role("Participant ID")),
                ("Time", f"{role('Time')} ({st.session_state['imp_time_label'].lower()})"),
                ("Measurements", role("Measurement")),
                ("Participant attributes", role("Participant attribute")),
                ("Ignored", role("Ignore")),
            ])
            ui.numbered_list([
                "Raw: the file is saved as it is.",
                "Bronze: a Parquet copy with the file name, row number and load time.",
                "Silver: types are checked, exact duplicates removed, conflicting rows flagged.",
                "Gold: the analysis table used by the Data page.",
                "Knowledge graph: one record per participant and time, linked to its source row.",
            ])
        left, back, forward = st.columns([4, 1, 1.4], vertical_alignment="center")
        left.html('<p class="nx-muted">Step 3 of 3</p>')
        back.button("Back", width="stretch", on_click=go, args=(2,))
        if forward.button("Run pipeline", type="primary", width="stretch"):
            run()
            st.rerun()
        return

    checks = result["last_run"]["checks"]
    flagged = checks["conflicting_rows"] + checks["invalid_time"] + checks["missing_participant"]
    ui.show_badge("Import completed", "success",
                  f"{result['name']} is ready. {checks['exact_duplicates_removed']:,} duplicates removed, "
                  f"{flagged:,} rows flagged.")
    ui.layer_track(stage_cards(result))
    pages = st.session_state["pages"]
    left, other, forward = st.columns([4, 1.3, 1.3], vertical_alignment="center")
    other.button("Import another file", width="stretch", on_click=reset)
    if forward.button("Open the dataset", type="primary", width="stretch"):
        open_dataset(result["slug"])
        st.switch_page(pages["data"])


for widget_key in ("imp_dataset_name", "imp_source", "imp_time_label"):
    if widget_key in st.session_state:
        st.session_state[widget_key] = st.session_state[widget_key]

actions = ui.page_header("Import a dataset", "Add a CSV file from a study. NOESIS maps its columns, runs the "
                                             "pipeline and adds it to the knowledge graph.")
step = st.session_state.get("imp_step", 1)
if step > 1 and "imp_frame" not in st.session_state:
    step = 1
with actions:
    if step > 1 and st.session_state.get("imp_result") is None:
        _, cancel = st.columns([2, 1])
        cancel.button("Cancel import", width="stretch", on_click=reset)

ui.stepper(steps_detail(step), step if st.session_state.get("imp_result") is None else 4)
{1: step_upload, 2: step_mapping, 3: step_run}[step]()
