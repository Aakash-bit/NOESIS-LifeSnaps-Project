from __future__ import annotations

import pandas as pd
import streamlit as st

from noesis import records
from noesis.datasets import LIFESNAPS_SLUG, Dataset, Table, display_names, get_dataset, load_table


def current_dataset() -> Dataset:
    return get_dataset(st.session_state.get("dataset", LIFESNAPS_SLUG))


@st.cache_data(show_spinner=False, max_entries=6)
def _cached_table(table: Table, mtime_ns: int) -> pd.DataFrame:
    return load_table(table)


def table_frame(dataset: Dataset, table: Table) -> pd.DataFrame:
    frame = _cached_table(table, table.path.stat().st_mtime_ns).copy()
    frame["Source"] = "LifeSnaps" if dataset.builtin else dataset.name
    if dataset.builtin:
        tests = records.test_records(table.key)
        if not tests.empty:
            tests = tests.reindex(columns=[c for c in frame.columns if c != "Source"])
            tests["Source"] = "Test record"
            frame = pd.concat([frame, tests], ignore_index=True)
    return frame


@st.cache_data(show_spinner=False)
def names(dataset: Dataset) -> dict[str, str]:
    return display_names(dataset)


def participant_label(dataset: Dataset):
    mapping = names(dataset)

    def label(pid: str) -> str:
        name = mapping.get(pid)
        return f"{name} ({pid[:8]})" if name else pid

    return label
