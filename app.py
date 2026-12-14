from html import escape

import streamlit as st

from noesis.datasets import LIFESNAPS_SLUG, all_datasets
from ui import theme

st.set_page_config(page_title="NOESIS", page_icon=":material/hub:", layout="wide",
                   initial_sidebar_state="expanded")
theme.apply()

PAGES = {
    "import": st.Page("ui/views/import_page.py", title="Import", icon=":material/upload_file:", url_path="import"),
    "data": st.Page("ui/views/data_page.py", title="Data", icon=":material/table_chart:", url_path="data",
                    default=True),
    "pipeline": st.Page("ui/views/pipeline_page.py", title="Pipeline", icon=":material/layers:",
                        url_path="pipeline"),
    "graph": st.Page("ui/views/graph_page.py", title="Knowledge graph", icon=":material/hub:", url_path="graph"),
    "assistant": st.Page("ui/views/assistant_page.py", title="Assistant", icon=":material/forum:",
                         url_path="assistant"),
}
st.session_state["pages"] = PAGES
navigation = st.navigation(list(PAGES.values()), position="hidden")

datasets = {d.slug: d for d in all_datasets()}
if "dataset_next" in st.session_state:
    st.session_state["dataset"] = st.session_state.pop("dataset_next")
if st.session_state.get("dataset") not in datasets:
    st.session_state["dataset"] = LIFESNAPS_SLUG

with st.sidebar:
    st.html(
        '<div class="nx-brand"><div class="nx-brand-mark">'
        '<span class="nx-icon" style="font-size:18px;color:#fff">hub</span></div>'
        '<div><div class="nx-brand-name">NOESIS</div><div class="nx-brand-sub">Data integration</div></div></div>')
    st.selectbox("Dataset", list(datasets), key="dataset", format_func=lambda slug: datasets[slug].name)
    st.write("")
    for page in PAGES.values():
        st.page_link(page, width="stretch")
    current = datasets[st.session_state["dataset"]]
    note = ("Built-in dataset, processed by the team pipeline." if current.builtin
            else f"Imported from {current.meta.get('source_file', 'a CSV file')}.")
    st.html(f'<div class="nx-side-note">{escape(note)}</div>')

navigation.run()
