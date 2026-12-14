from pathlib import Path
from datetime import date
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import os
import html
import rdf_kg
from rdf_tab import render_rdf_tab
from pyvis.network import Network
from ai.data_assistant import NOESISDataAssistant

ROOT = Path(__file__).resolve().parent
GOLD_DIR = ROOT / "data" / "gold"
DEMO_DIR = ROOT / "data" / "demo"
INPUT_DIR = DEMO_DIR / "input"
BRONZE_DIR = DEMO_DIR / "bronze"
SILVER_DIR = DEMO_DIR / "silver"
DEMO_GOLD_DIR = DEMO_DIR / "gold"

for folder in (INPUT_DIR, BRONZE_DIR, SILVER_DIR, DEMO_GOLD_DIR):
    folder.mkdir(parents=True, exist_ok=True)

DAILY_GOLD_FILE = GOLD_DIR / "daily_analytics.parquet"
HOURLY_GOLD_FILE = GOLD_DIR / "hourly_analytics.parquet"

DAILY_INPUT_CSV = INPUT_DIR / "new_daily_records.csv"
HOURLY_INPUT_CSV = INPUT_DIR / "new_hourly_records.csv"
DAILY_BRONZE_FILE = BRONZE_DIR / "daily_demo_bronze.parquet"
HOURLY_BRONZE_FILE = BRONZE_DIR / "hourly_demo_bronze.parquet"
DAILY_SILVER_FILE = SILVER_DIR / "daily_demo_silver.parquet"
HOURLY_SILVER_FILE = SILVER_DIR / "hourly_demo_silver.parquet"
DAILY_DEMO_GOLD_FILE = DEMO_GOLD_DIR / "daily_analytics_demo.parquet"
HOURLY_DEMO_GOLD_FILE = DEMO_GOLD_DIR / "hourly_analytics_demo.parquet"

st.set_page_config(
    page_title="NOESIS | LifeSnaps Data Explorer",
    page_icon="📊",
    layout="wide",
)
st.title("NOESIS — LifeSnaps Data Explorer")
st.caption(
    "Class demo: add a daily or hourly observation through separate "
    "Input → Bronze → Silver → Gold demo artifacts."
)


def read_parquet(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")
    return pd.read_parquet(path)


def existing_input(path: Path, columns: list[str]) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=columns)
    df = pd.read_csv(path)
    for col in columns:
        if col not in df.columns:
            df[col] = None
    return df[columns]


def persist_record(
        record: dict,
        source_gold: Path,
        input_csv: Path,
        bronze_path: Path,
        silver_path: Path,
        demo_gold_path: Path,
        keys: list[str],
) -> tuple[int, int, int]:
    """Validate one new demo record and write isolated demo artifacts."""
    production_gold = read_parquet(source_gold)
    columns = list(production_gold.columns)

    incoming = pd.DataFrame([record])
    for col in columns:
        if col not in incoming.columns:
            incoming[col] = None
    incoming = incoming[columns]

    previous = existing_input(input_csv, columns)
    incoming["date"] = pd.to_datetime(
        incoming["date"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")
    previous["date"] = pd.to_datetime(
        previous["date"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")

    if incoming["date"].isna().any():
        raise ValueError("Invalid date.")

    if "hour" in keys:
        incoming["hour"] = pd.to_numeric(incoming["hour"], errors="coerce")
        if (
                incoming["hour"].isna().any()
                or (~incoming["hour"].between(0, 23)).any()
                or (incoming["hour"] % 1 != 0).any()
        ):
            raise ValueError("Hour must be a whole number from 0 to 23.")
        incoming["hour"] = incoming["hour"].astype(int)
        if not previous.empty:
            previous["hour"] = pd.to_numeric(previous["hour"], errors="coerce")

    for key in keys:
        if incoming[key].isna().any():
            raise ValueError(f"Required field {key} cannot be empty.")

    if not previous.empty:
        old_keys = previous[keys].astype(str)
        new_keys = incoming[keys].astype(str)
        if old_keys.merge(new_keys, on=keys, how="inner").shape[0]:
            raise ValueError(
                "A demo record with this participant/date/time already exists. "
                "Choose a different key."
            )

    combined_input = pd.concat([previous, incoming], ignore_index=True)
    if "quality_flag" in combined_input.columns:
        combined_input["quality_flag"] = combined_input["quality_flag"].fillna("valid")

    # Bronze: persist all demo input records.
    combined_input.to_parquet(bronze_path, index=False)

    # Silver: normalize dates and verify unique keys.
    silver = combined_input.copy()
    silver["date"] = pd.to_datetime(silver["date"], errors="coerce")
    if silver["date"].isna().any():
        raise ValueError("Silver date validation failed.")
    silver["date"] = silver["date"].dt.strftime("%Y-%m-%d")
    if silver.duplicated(keys).any():
        raise ValueError("Duplicate key detected in Silver.")
    silver.to_parquet(silver_path, index=False)

    # Gold demo: production Gold + accepted demo records. Production Gold stays unchanged.
    combined_gold = pd.concat(
        [production_gold, silver], ignore_index=True
    )
    combined_gold["date"] = pd.to_datetime(
        combined_gold["date"], errors="coerce"
    )
    sort_columns = ["date"] + (["hour"] if "hour" in combined_gold.columns else [])
    combined_gold = combined_gold.sort_values(sort_columns).reset_index(drop=True)
    combined_gold.to_parquet(demo_gold_path, index=False)

    # Save the CSV only after the validation stages pass.
    combined_input.to_csv(input_csv, index=False)
    return len(combined_input), len(silver), len(combined_gold)



def delete_demo_record(granularity: str, participant_id: str, date_value: str,
                       hour: int | None = None) -> dict:
    """Delete only a precisely selected NOESIS Streamlit demo record."""
    if granularity not in ("daily", "hourly"):
        raise ValueError("Choose Daily or Hourly.")
    if not participant_id.strip():
        raise ValueError("Participant ID is required.")

    if granularity == "daily":
        observation_key = f"{participant_id}|{date_value}|daily"
        input_csv, bronze, silver, demo_gold, production_gold = (
            DAILY_INPUT_CSV, DAILY_BRONZE_FILE, DAILY_SILVER_FILE,
            DAILY_DEMO_GOLD_FILE, DAILY_GOLD_FILE
        )
        key_cols = ["id", "date"]
        params = {"key": observation_key}
    else:
        if hour is None or not 0 <= int(hour) <= 23:
            raise ValueError("Hourly records require an hour from 0 to 23.")
        observation_key = f"{participant_id}|{date_value}|hour={int(hour)}"
        input_csv, bronze, silver, demo_gold, production_gold = (
            HOURLY_INPUT_CSV, HOURLY_BRONZE_FILE, HOURLY_SILVER_FILE,
            HOURLY_DEMO_GOLD_FILE, HOURLY_GOLD_FILE
        )
        key_cols = ["id", "date", "hour"]
        params = {"key": observation_key}

    graph_deleted = rdf_kg.delete_record(
        granularity, participant_id, date_value, hour
    )

    # Remove the same key from the isolated demo files, if present.
    local_deleted = 0
    if input_csv.exists():
        demo_df = pd.read_csv(input_csv)
        if all(col in demo_df.columns for col in key_cols):
            demo_df["date"] = pd.to_datetime(
                demo_df["date"], errors="coerce"
            ).dt.strftime("%Y-%m-%d")
            mask = (
                demo_df["id"].astype(str).eq(participant_id)
                & demo_df["date"].eq(date_value)
            )
            if granularity == "hourly":
                mask &= pd.to_numeric(demo_df["hour"], errors="coerce").eq(int(hour))
            local_deleted = int(mask.sum())
            demo_df = demo_df.loc[~mask].copy()
            demo_df.to_csv(input_csv, index=False)
            demo_df.to_parquet(bronze, index=False)
            silver_df = demo_df.copy()
            if not silver_df.empty:
                silver_df["date"] = pd.to_datetime(
                    silver_df["date"], errors="coerce"
                ).dt.strftime("%Y-%m-%d")
            silver_df.to_parquet(silver, index=False)
            production_df = read_parquet(production_gold)
            combined = pd.concat([production_df, silver_df], ignore_index=True)
            combined["date"] = pd.to_datetime(combined["date"], errors="coerce")
            sort_cols = ["date"] + (["hour"] if "hour" in combined.columns else [])
            combined = combined.sort_values(sort_cols).reset_index(drop=True)
            combined.to_parquet(demo_gold, index=False)

    return {
        "graph_deleted": graph_deleted,
        "local_deleted": local_deleted,
        "observation_key": observation_key,
    }



def pipeline_status():
    st.subheader("Demo pipeline artifacts")
    artifacts = [
        ("Daily input CSV", DAILY_INPUT_CSV),
        ("Daily Bronze", DAILY_BRONZE_FILE),
        ("Daily Silver", DAILY_SILVER_FILE),
        ("Daily demo Gold", DAILY_DEMO_GOLD_FILE),
        ("Hourly input CSV", HOURLY_INPUT_CSV),
        ("Hourly Bronze", HOURLY_BRONZE_FILE),
        ("Hourly Silver", HOURLY_SILVER_FILE),
        ("Hourly demo Gold", HOURLY_DEMO_GOLD_FILE),
    ]
    for label, path in artifacts:
        st.write(("✅ " if path.exists() else "⏳ ") + f"**{label}:** {path}")


if not DAILY_GOLD_FILE.exists() or not HOURLY_GOLD_FILE.exists():
    st.error("Gold files not found. Run scripts/07_create_gold.py first.")
    st.stop()

try:
    daily_source = read_parquet(DAILY_GOLD_FILE)
    hourly_source = read_parquet(HOURLY_GOLD_FILE)
except Exception as exc:
    st.error(f"Could not load Gold datasets: {exc}")
    st.stop()


# Keep the full RDF graph in Streamlit's process-wide resource cache.
# The cache key changes if either source Gold Parquet file is replaced.
_daily_stat = DAILY_GOLD_FILE.stat()
_hourly_stat = HOURLY_GOLD_FILE.stat()
RDF_CACHE_KEY = (
    f"daily:{_daily_stat.st_size}:{_daily_stat.st_mtime_ns}|"
    f"hourly:{_hourly_stat.st_size}:{_hourly_stat.st_mtime_ns}"
)


@st.cache_resource(show_spinner=False)
def _load_full_rdf_graph(cache_key: str):
    # cache_key is intentionally part of the function signature so a changed
    # Gold source file invalidates this in-memory graph resource.
    return rdf_kg.load_or_build(daily_source, hourly_source)

tab_add, tab_view, tab_pipeline, tab_graph, tab_delete, tab_ai = st.tabs(
    [
        "➕ Add New Data",
        "📋 View Data",
        "🔄 Data Pipeline",
        "🕸️ RDF Knowledge Graph",
        "🗑️ Delete Test Data",
        "🤖 AI Assistant",
    ]
)

with tab_add:
    granularity = st.radio(
        "Observation type", ["Daily", "Hourly"], horizontal=True
    )

    if granularity == "Daily":
        st.subheader("Add a daily observation")
        st.info("Use a synthetic demo participant. Production Gold is read-only.")

        with st.form("daily_form"):
            left, right = st.columns(2)
            with left:
                participant_id = st.text_input(
                    "Participant ID *", value="DEMO_NOESIS_001"
                ).strip()
                observation_date = st.date_input(
                    "Date *", value=date(2022, 1, 23)
                )
                steps = st.number_input(
                    "Steps", min_value=0, max_value=100000, value=8500, step=100
                )
                calories = st.number_input(
                    "Calories", min_value=0.0, value=2100.0, step=50.0
                )
                distance = st.number_input(
                    "Distance (source units)", min_value=0.0, value=6.2, step=0.1
                )
            with right:
                resting_hr = st.number_input(
                    "Resting heart rate (bpm)", min_value=0, max_value=250, value=62
                )
                minutes_asleep = st.number_input(
                    "Minutes asleep", min_value=0, max_value=1440, value=420
                )
                minutes_awake = st.number_input(
                    "Minutes awake", min_value=0, max_value=1440, value=35
                )
                sleep_efficiency = st.number_input(
                    "Sleep efficiency (%)", min_value=0.0, max_value=100.0, value=92.0
                )
                stress_score = st.number_input(
                    "Stress score (optional; 0 means missing)",
                    min_value=0.0, value=0.0, step=0.1
                )

            submit_daily = st.form_submit_button(
                "Add Daily Observation", type="primary"
            )

        if submit_daily:
            if not participant_id:
                st.error("Participant ID is required.")
            else:
                record = {
                    "id": participant_id,
                    "date": observation_date.isoformat(),
                    "steps": int(steps),
                    "calories": float(calories),
                    "distance": float(distance),
                    "resting_hr": int(resting_hr),
                    "sleep_duration": None,
                    "minutesAsleep": int(minutes_asleep),
                    "minutesAwake": int(minutes_awake),
                    "sleep_efficiency": float(sleep_efficiency),
                    "stress_score": None if stress_score == 0 else float(stress_score),
                    "quality_flag": "valid",
                    "measurement_count": 7 + int(stress_score != 0),
                }
                try:
                    counts = persist_record(
                        record, DAILY_GOLD_FILE, DAILY_INPUT_CSV,
                        DAILY_BRONZE_FILE, DAILY_SILVER_FILE,
                        DAILY_DEMO_GOLD_FILE, ["id", "date"]
                    )
                    st.success("Daily observation processed successfully.")
                    try:
                        st.success(rdf_kg.sync_record(record, "daily"))
                    except Exception as neo_exc:
                        st.warning(
                            "The demo Input/Bronze/Silver/Gold files were saved, "
                            f"but the RDF knowledge-graph sync failed: {neo_exc}"
                        )
                    a, b, c = st.columns(3)
                    a.metric("Demo input rows", counts[0])
                    b.metric("Demo Silver rows", counts[1])
                    c.metric("Demo Gold rows", counts[2])
                    st.dataframe(
                        pd.read_parquet(DAILY_DEMO_GOLD_FILE).tail(5),
                        use_container_width=True, hide_index=True
                    )
                except Exception as exc:
                    st.error(str(exc))

    else:
        st.subheader("Add an hourly observation")
        st.info("Hourly duplicate key: participant ID + date + hour.")

        with st.form("hourly_form"):
            left, right = st.columns(2)
            with left:
                participant_id = st.text_input(
                    "Participant ID *", value="DEMO_NOESIS_001",
                    key="hourly_participant_id"
                ).strip()
                observation_date = st.date_input(
                    "Date *", value=date(2022, 1, 23), key="hourly_date"
                )
                hour = st.number_input(
                    "Hour (0–23) *", min_value=0, max_value=23, value=9
                )
                steps = st.number_input(
                    "Steps", min_value=0, max_value=100000, value=500, step=50,
                    key="hourly_steps"
                )
                calories = st.number_input(
                    "Calories", min_value=0.0, value=120.0, step=10.0,
                    key="hourly_calories"
                )
            with right:
                distance = st.number_input(
                    "Distance (source units)", min_value=0.0, value=0.5, step=0.1,
                    key="hourly_distance"
                )
                bpm = st.number_input(
                    "Heart rate (BPM)", min_value=0, max_value=250, value=75
                )
                temperature = st.number_input(
                    "Temperature (optional; 0 means missing)",
                    value=0.0, step=0.1
                )

            submit_hourly = st.form_submit_button(
                "Add Hourly Observation", type="primary"
            )

        if submit_hourly:
            if not participant_id:
                st.error("Participant ID is required.")
            else:
                record = {
                    "id": participant_id,
                    "date": observation_date.isoformat(),
                    "hour": int(hour),
                    "steps": int(steps),
                    "calories": float(calories),
                    "distance": float(distance),
                    "bpm": int(bpm),
                    "temperature": None if temperature == 0 else float(temperature),
                    "quality_flag": "valid",
                    "measurement_count": 5 + int(temperature != 0),
                }
                try:
                    counts = persist_record(
                        record, HOURLY_GOLD_FILE, HOURLY_INPUT_CSV,
                        HOURLY_BRONZE_FILE, HOURLY_SILVER_FILE,
                        HOURLY_DEMO_GOLD_FILE, ["id", "date", "hour"]
                    )
                    st.success("Hourly observation processed successfully.")
                    try:
                        st.success(rdf_kg.sync_record(record, "hourly"))
                    except Exception as neo_exc:
                        st.warning(
                            "The demo Input/Bronze/Silver/Gold files were saved, "
                            f"but the RDF knowledge-graph sync failed: {neo_exc}"
                        )
                    a, b, c = st.columns(3)
                    a.metric("Demo input rows", counts[0])
                    b.metric("Demo Silver rows", counts[1])
                    c.metric("Demo Gold rows", counts[2])
                    st.dataframe(
                        pd.read_parquet(HOURLY_DEMO_GOLD_FILE).tail(10),
                        use_container_width=True, hide_index=True
                    )
                except Exception as exc:
                    st.error(str(exc))

with tab_view:
    view_type = st.radio(
        "Dataset to view", ["Daily", "Hourly"], horizontal=True,
        key="view_type"
    )
    if view_type == "Daily":
        demo_file, base_file = DAILY_DEMO_GOLD_FILE, DAILY_GOLD_FILE
    else:
        demo_file, base_file = HOURLY_DEMO_GOLD_FILE, HOURLY_GOLD_FILE

    display_df = (
        pd.read_parquet(demo_file)
        if demo_file.exists()
        else pd.read_parquet(base_file)
    )
    st.metric("Rows displayed", f"{len(display_df):,}")
    sort_columns = ["date"] + (["hour"] if "hour" in display_df.columns else [])
    display_df = display_df.sort_values(sort_columns, ascending=False)
    st.dataframe(display_df.head(100), use_container_width=True, hide_index=True)

with tab_pipeline:
    st.subheader("Input → Bronze → Silver → Gold")
    st.write(
        "Daily and hourly records use separate schemas and separate demo files. "
        "The production Gold files are never modified by this application."
    )
    pipeline_status()


with tab_graph:
    st.subheader("NOESIS RDF Knowledge Graph")

    if st.button("Load RDF Knowledge Graph", type="primary"):
        st.session_state["rdf_graph_requested"] = True

    if st.session_state.get("rdf_graph_requested", False):
        try:
            with st.spinner(
                "Loading the complete LifeSnaps RDF graph. "
                "The first load can take several minutes; please keep this page open..."
            ):
                rdf_kg._SHARED_GRAPH = _load_full_rdf_graph(RDF_CACHE_KEY)
            render_rdf_tab(daily_source, hourly_source)
        except Exception as rdf_exc:
            st.error(f"Could not load the complete RDF knowledge graph: {rdf_exc}")
    else:
        st.info(
            "The RDF Knowledge Graph is not loaded yet. "
            "Click the button above to explore participants and relationships."
        )


with tab_delete:
    st.subheader("Delete a Streamlit demo record")
    st.warning(
        "This tool only deletes records explicitly tagged as 'NOESIS Streamlit demo' "
        "in the RDF knowledge graph. It also removes the matching record from the isolated demo CSV/Parquet "
        "files. The original LifeSnaps Gold files are not modified."
    )
    delete_kind = st.radio(
        "Record type to delete", ["Daily", "Hourly"], horizontal=True, key="delete_kind"
    )
    with st.form("delete_demo_record_form"):
        delete_participant = st.text_input(
            "Exact Participant ID", value="DEMO_NOESIS_001", key="delete_participant"
        ).strip()
        delete_date = st.date_input(
            "Exact observation date", value=date(2022, 1, 23), key="delete_date"
        )
        delete_hour = None
        if delete_kind == "Hourly":
            delete_hour = st.number_input(
                "Exact hour (0–23)", min_value=0, max_value=23, value=9,
                key="delete_hour"
            )
        confirm_delete = st.checkbox(
            "I confirm that I want to delete only this exact demo record.",
            key="confirm_delete_demo"
        )
        delete_submit = st.form_submit_button("Delete selected demo record", type="primary")

    if delete_submit:
        if not delete_participant:
            st.error("Enter the exact participant ID.")
        elif not confirm_delete:
            st.error("Tick the confirmation box before deleting.")
        else:
            try:
                result = delete_demo_record(
                    "daily" if delete_kind == "Daily" else "hourly",
                    delete_participant,
                    delete_date.isoformat(),
                    int(delete_hour) if delete_hour is not None else None,
                )
                st.success(
                    f"Finished. RDF activities deleted: {result['graph_deleted']}; "
                    f"matching local demo rows removed: {result['local_deleted']}."
                )
                if result["graph_deleted"] == 0 and result["local_deleted"] == 0:
                    st.info(
                        "No matching tagged demo record was found. Original LifeSnaps "
                        "records are intentionally protected by this UI."
                    )
                st.caption(f"Checked record key: {result['observation_key']}")
            except Exception as delete_exc:
                st.error(f"Could not delete the selected demo record: {delete_exc}")
with tab_ai:
    st.subheader("NOESIS AI Data Assistant")
    st.caption(
        "Ask questions about the historical LifeSnaps Gold datasets. "
        "Python analytics calculates the results; Qwen explains them."
    )
    st.info(
        "The assistant currently analyses the original Gold Parquet datasets. "
        "It does not include newly added demo records in its answers."
    )

    if "noesis_ai_messages" not in st.session_state:
        st.session_state.noesis_ai_messages = []

    with st.form("noesis_ai_question_form", clear_on_submit=True):
        user_question = st.text_input(
            "Your question",
            placeholder=(
                "Example: What is the average heart rate in the dataset?"
            ),
        )
        ask_ai = st.form_submit_button("Ask NOESIS AI", type="primary")

    if ask_ai:
        if not user_question.strip():
            st.warning("Please enter a question.")
        else:
            try:
                with st.spinner("Analysing Gold data and generating an answer..."):
                    data_assistant = NOESISDataAssistant()
                    ai_result = data_assistant.ask(user_question.strip())
                st.session_state.noesis_ai_messages.append(
                    {
                        "question": user_question.strip(),
                        "result": ai_result,
                    }
                )
            except Exception as ai_exc:
                st.error(f"NOESIS AI could not answer this question: {ai_exc}")

    if st.session_state.noesis_ai_messages:
        st.divider()
        st.subheader("Conversation")

        for message in reversed(st.session_state.noesis_ai_messages):
            st.markdown(f"**You:** {message['question']}")
            st.markdown(f"**NOESIS AI:** {message['result']['answer']}")

            with st.expander("View verified analytics results"):
                st.write(
                    f"**Python analytics tool:** "
                    f"`{message['result']['tool_used']}`"
                )
                st.json(message["result"]["data"])

            st.divider()

        if st.button("Clear conversation", key="clear_noesis_ai_chat"):
            st.session_state.noesis_ai_messages = []
            st.rerun()

st.divider()
st.caption(
    "NOESIS class demo | Historical LifeSnaps + clearly labelled synthetic records | "
    "Not a medical diagnostic system."
)


