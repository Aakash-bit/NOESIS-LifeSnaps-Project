import shutil
from datetime import date, datetime

import pandas as pd
import streamlit as st

from noesis import records
from noesis.datasets import LIFESNAPS_SLUG
from ui import charts
from ui import components as ui
from ui.data import current_dataset, participant_label, table_frame

STEP_THRESHOLD = 5000

dataset = current_dataset()
label = participant_label(dataset)
granularity = st.session_state.get("data_granularity") or dataset.tables[0].key
if granularity not in dataset.table_keys:
    granularity = dataset.tables[0].key
table = dataset.table(granularity)
frame = table_frame(dataset, table)
time_col, pid_col = table.time, table.participant
measures = [m for m in table.measures if m.column in frame]


def describe_dataset() -> str:
    people = frame[pid_col].nunique()
    if dataset.builtin:
        span = frame[time_col].dropna()
        return (f"Fitbit and survey data from {people} participants, "
                f"{ui.day(span.min())} to {ui.day(span.max())}.")
    created = datetime.fromisoformat(dataset.meta["created_at"])
    source = f" Source: {dataset.source}." if dataset.source else ""
    return f"Imported from {dataset.meta['source_file']} on {ui.day(created.astimezone())}.{source}"


@st.dialog("Add a test record")
def add_record_dialog() -> None:
    st.caption("Test records go through the same Bronze, Silver and Gold steps and are added to the knowledge "
               "graph. They stay separate from the LifeSnaps files and can be removed at any time.")
    kind = st.segmented_control("Granularity", ["daily", "hourly"], default="daily",
                                format_func=str.capitalize, key="test_kind")
    kind = kind or "daily"
    with st.form("test_record", border=False):
        left, right = st.columns(2)
        pid = left.text_input("Participant ID", value=records.DEFAULT_PARTICIPANT)
        when = right.date_input("Date", value=date(2022, 1, 23), format="DD/MM/YYYY")
        hour = st.number_input("Hour", 0, 23, 12) if kind == "hourly" else None
        values = {}
        columns = st.columns(2)
        for index, (field, caption, minimum, step) in enumerate(records.FIELDS[kind]):
            values[field] = columns[index % 2].number_input(caption, min_value=minimum, value=None, step=step)
        submitted = st.form_submit_button("Add record", type="primary", width="stretch")
    if submitted:
        record = {"id": pid.strip(), "date": when.isoformat(), **values, "quality_flag": "valid",
                  "measurement_count": sum(v is not None for v in values.values())}
        if hour is not None:
            record["hour"] = int(hour)
        try:
            with st.spinner("Saving the record and updating the knowledge graph"):
                records.add_test_record(kind, record)
        except ValueError as exc:
            st.error(str(exc))
            return
        st.session_state["data_notice"] = f"Test record added for {record['id']} on {when:%d %b %Y}."
        st.rerun()


@st.dialog("Remove test records")
def remove_records_dialog() -> None:
    options = {}
    for kind in ("daily", "hourly"):
        tests = records.test_records(kind)
        if tests.empty:
            continue
        keys = records.record_keys(kind, tests)
        for key in keys:
            parts = key.split("|")
            text = f"{kind.capitalize()}: {parts[0]}, {ui.day(pd.Timestamp(parts[1]))}"
            if kind == "hourly":
                text += f", {int(parts[2]):02d}:00"
            options[(kind, key)] = text
    if not options:
        st.write("There are no test records.")
        return
    chosen = st.multiselect("Records", list(options), default=list(options), format_func=options.get)
    st.caption("They are removed from the test files and from the knowledge graph. LifeSnaps records are "
               "never touched.")
    if st.button("Remove selected", type="primary", disabled=not chosen, width="stretch"):
        removed = 0
        with st.spinner("Removing records and updating the knowledge graph"):
            for kind in ("daily", "hourly"):
                keys = [key for k, key in chosen if k == kind]
                if keys:
                    removed += records.remove_test_records(kind, keys)
        st.session_state["data_notice"] = f"{removed} test record{'s' if removed != 1 else ''} removed."
        st.rerun()


@st.dialog("Remove this dataset")
def remove_dataset_dialog() -> None:
    st.write(f"This deletes **{dataset.name}**: the copy of {dataset.meta['source_file']}, every layer built "
             "from it and its knowledge graph. The original file on your computer is not affected.")
    confirm = st.text_input("Type the dataset name to confirm")
    if st.button("Remove dataset", type="primary", disabled=confirm.strip() != dataset.name,
                 width="stretch"):
        shutil.rmtree(dataset.folder)
        st.session_state["dataset_next"] = LIFESNAPS_SLUG
        st.session_state["data_notice"] = f"{dataset.name} was removed."
        st.rerun()


actions = ui.page_header(dataset.name, describe_dataset())
if notice := st.session_state.pop("data_notice", None):
    st.toast(notice, icon=":material/check_circle:")

if dataset.builtin:
    daily = table_frame(dataset, dataset.table("daily"))
    hourly = table_frame(dataset, dataset.table("hourly"))
    cards = [("Participants", ui.number(daily[pid_col].nunique())),
             ("Daily records", ui.number(len(daily))),
             ("Hourly records", ui.number(len(hourly))),
             ("Days covered", ui.number(daily[time_col].dt.normalize().nunique()))]
else:
    times = frame[time_col].dropna()
    span = (f"Day {times.min():,.0f} to {times.max():,.0f}" if table.time_kind == "day"
            else f"{(times.max() - times.min()).days + 1:,} days")
    cards = [("Participants", ui.number(frame[pid_col].nunique())), ("Records", ui.number(len(frame))),
             ("Measurements", ui.number(len(measures))), ("Time span", span)]
for column, (name, value) in zip(st.columns(4), cards):
    column.metric(name, value, border=True)

people = (frame.dropna(subset=[measures[0].column]) if measures else frame)[pid_col].value_counts()
participants = list(people.index) + sorted(set(frame[pid_col]) - set(people.index))
if st.session_state.get("data_participant") not in participants:
    st.session_state["data_participant"] = participants[0]

filters = st.columns([1.3, 1.3, 1, 1] if dataset.builtin else [1.3, 1.3, 1.4])
participant = filters[0].selectbox("Participant", participants, key="data_participant", format_func=label)
rows = frame[frame[pid_col] == participant].sort_values([time_col, *([table.hour] if table.hour else [])])
times = rows[time_col].dropna()

if table.time_kind == "day":
    low, high = int(times.min()), int(times.max())
    period = filters[1].slider("Period (day number)", low, max(high, low + 1), (low, max(high, low + 1)),
                               key=f"data_days_{participant}")
    in_period = rows[time_col].between(*period)
else:
    first, last = times.min().date(), times.max().date()
    default_start = max(first, last - pd.Timedelta(days=6).to_pytimedelta()) if table.hour else first
    period = filters[1].date_input("Period", (default_start, last), min_value=first, max_value=last,
                                   format="DD/MM/YYYY", key=f"data_period_{participant}_{granularity}")
    start, end = (period[0], period[-1]) if isinstance(period, tuple) and period else (first, last)
    in_period = rows[time_col].dt.date.between(start, end)
view = rows[in_period].copy()

if dataset.builtin:
    filters[2].segmented_control("Granularity", ["daily", "hourly"], key="data_granularity",
                                 default=granularity, format_func=str.capitalize)
else:
    chosen = filters[2].multiselect("Measurements", [m.column for m in measures],
                                    default=[m.column for m in measures[:2]], max_selections=3,
                                    key=f"data_measures_{dataset.slug}")

x = time_col
if table.hour:
    view["_moment"] = view[time_col] + pd.to_timedelta(view[table.hour], unit="h")
    x = "_moment"

chart_col, missing_col = st.columns([2.1, 1], gap="medium")
with chart_col, ui.card("chart"):
    if dataset.builtin:
        steps_label, second = "Steps", ("resting_hr" if granularity == "daily" else "bpm")
        second_label = table.measure(second).title
        ui.card_title(f"Steps and {second_label[0].lower() + second_label[1:]}",
                      f"{label(participant)}, {len(view):,} {'days' if granularity == 'daily' else 'hours'}")
        if view.empty:
            st.info("No records in this period.")
        else:
            threshold = STEP_THRESHOLD if granularity == "daily" else None
            st.plotly_chart(charts.bars(view, x, "steps", steps_label, "date", threshold),
                            width="stretch", config=charts.CONFIG, theme=None)
            st.plotly_chart(charts.line(view, x, second, second_label, "date"), width="stretch",
                            config=charts.CONFIG, theme=None)
            unit = "days" if granularity == "daily" else "hours"
            missing_second = int(view[second].isna().sum())
            summary = f"{second_label} is missing on {missing_second} of these {len(view)} {unit}."
            if threshold:
                summary += f" {int((view['steps'] < threshold).sum())} {unit} are under {threshold:,} steps."
            st.caption(summary)
    else:
        ui.card_title("Measurements over time", f"{label(participant)}, {len(view):,} records")
        if view.empty or not chosen:
            st.info("Pick at least one measurement." if not chosen else "No records in this period.")
        for index, column in enumerate(chosen):
            measure = table.measure(column)
            st.plotly_chart(charts.line(view, x, column, measure.title, table.time_kind,
                                        color=charts.SERIES[index % 3]),
                            width="stretch", config=charts.CONFIG, theme=None, key=f"chart_{column}")
        if view[x].duplicated().any():
            st.caption("Some time points hold several values for this participant, so each value is drawn as a "
                       "dot. The Pipeline page counts these conflicting rows.")

with missing_col, ui.card("missing"):
    ui.card_title("Missing values", f"Share of empty cells, all participants, {granularity} table")
    missing = pd.Series({m.title: frame[m.column].isna().mean() * 100 for m in measures})
    if missing.max() == 0:
        ui.show_badge("No missing values", "success", "Every measurement cell is filled.")
    else:
        st.plotly_chart(charts.missing_bars(missing), width="stretch", config=charts.CONFIG, theme=None)
        st.caption("Amber bars: more than half of the values are missing.")

with ui.card("table"):
    noun = {"daily": "Daily records", "hourly": "Hourly records"}.get(granularity, "Records")
    ui.card_title(noun, f"{label(participant)}, {len(view):,} rows in this period")
    shown = [time_col, *([table.hour] if table.hour else []), *table.attributes, *[m.column for m in measures]]
    shown += [c for c in ("quality_flag", *(["Source"] if dataset.builtin else [])) if c in view]
    config = {time_col: st.column_config.DateColumn("Date", format="D MMM YYYY") if table.time_kind == "date"
              else st.column_config.NumberColumn("Day", format="%d") if table.time_kind == "day"
              else st.column_config.DatetimeColumn("Time", format="D MMM YYYY, HH:mm"),
              "quality_flag": st.column_config.TextColumn("Quality")}
    if table.hour:
        config[table.hour] = st.column_config.NumberColumn("Hour", format="%02d:00")
    for m in measures:
        config[m.column] = st.column_config.NumberColumn(m.title, format=ui.number_format(view[m.column]))
    st.dataframe(view[shown], hide_index=True, width="stretch", column_config=config,
                 height=ui.table_height(len(view)))

with actions:
    buttons = st.columns([1, 1.15, 1] if dataset.builtin else [0.7, 1, 1])
    export = view[shown].copy()
    buttons[-1].download_button("Export CSV", export.to_csv(index=False).encode("utf-8"),
                                file_name=f"{dataset.slug}_{participant}_{granularity}.csv", mime="text/csv",
                                type="primary", width="stretch", icon=":material/download:")
    if dataset.builtin:
        has_tests = any(not records.test_records(k).empty for k in ("daily", "hourly"))
        if buttons[0].button("Add test record", width="stretch"):
            add_record_dialog()
        if buttons[1].button("Remove test records", width="stretch", disabled=not has_tests):
            remove_records_dialog()
    elif buttons[1].button("Remove dataset", width="stretch"):
        remove_dataset_dialog()
