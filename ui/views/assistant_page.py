import numbers
import pandas as pd
import streamlit as st

from noesis import assistant
from ui import components as ui
from ui.data import current_dataset, names

dataset = current_dataset()
ui.page_header("Assistant", "Ask a question in plain English. Figures are computed from the Gold tables first, "
                            "then a local model explains them.")

if not dataset.builtin:
    with ui.card("unavailable"):
        ui.card_title("Available for LifeSnaps only",
                      "The assistant's calculations are written for the LifeSnaps tables. Pick LifeSnaps in the "
                      "sidebar to use it.")
    st.stop()

people = names(dataset)


def humanize(key: str) -> str:
    text = key.replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def readable(value) -> str:
    if isinstance(value, bool) or not isinstance(value, numbers.Number) or pd.isna(value):
        return "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def show_figures(tool: str, figures, key: str) -> None:
    title, source = assistant.TOOLS.get(tool, (humanize(tool), "Gold tables"))
    with st.container(border=True, key=f"card_fig_{key}"):
        ui.show_badge("From Gold data", "success", f"{title}, {source}")
        if not isinstance(figures, dict):
            st.write(figures)
            return
        scalars = [(humanize(k), readable(v)) for k, v in figures.items()
                   if not isinstance(v, (list, dict)) and v is not None]
        if scalars:
            ui.key_values(scalars)
        for key, value in figures.items():
            if isinstance(value, list) and value and isinstance(value[0], dict):
                table = pd.DataFrame(value)
                if "participant_id" in table:
                    table.insert(0, "Participant", table["participant_id"].map(people).fillna(table["participant_id"]))
                numeric = table.select_dtypes("number").columns
                table[numeric] = table[numeric].map(readable)
                config = {humanize(c): st.column_config.TextColumn(alignment="right") for c in numeric}
                st.dataframe(table.rename(columns=humanize), hide_index=True, width="stretch",
                             column_config=config, height=ui.table_height(len(table), 320))


def show_message(message: dict, key: str) -> None:
    with st.chat_message(message["role"], avatar=":material/person:" if message["role"] == "user"
                         else ":material/hub:"):
        if message["role"] == "user":
            st.write(message["content"])
            return
        if message.get("answer"):
            st.markdown(message["answer"])
        show_figures(message["tool"], message["figures"], key)
        if message.get("error"):
            st.warning(message["error"], icon=":material/error:")
            st.caption(message.get("error_detail", ""))


def answer(question: str) -> dict:
    with st.chat_message("assistant", avatar=":material/hub:"):
        with st.spinner("Computing the figures from the Gold tables"):
            tool, figures = assistant.compute(question)
        show_figures(tool, figures, "pending")
        reply = {"role": "assistant", "tool": tool, "figures": figures}
        try:
            with st.spinner(f"Writing the answer with {assistant.model_name()}"):
                reply["answer"] = assistant.explain(question, tool, figures)
        except Exception as exc:
            reply["error"] = (f"The local model did not answer, so only the computed figures are shown. "
                              f"Start Ollama and install {assistant.model_name()} to get a written answer.")
            reply["error_detail"] = str(exc)
    return reply


history = st.session_state.setdefault("chat", [])
chat, side = st.columns([2.2, 1], gap="medium")
with side:
    with ui.card("suggest"):
        ui.card_title("Try asking")
        for index, suggestion in enumerate(assistant.SUGGESTIONS):
            if st.button(suggestion, key=f"suggest_{index}", width="stretch"):
                st.session_state["pending_question"] = suggestion
    with ui.card("how"):
        ui.card_title("How answers are made")
        ui.numbered_list([
            "Your question picks one of six calculations on the Gold tables.",
            "Python computes the figures, so every number comes from the data.",
            "The local model explains those figures and nothing else.",
        ])
        st.caption(f"Model: {assistant.model_name()}, run by Ollama.")
        if history and st.button("Clear conversation", width="stretch"):
            st.session_state["chat"] = []
            st.rerun()

question = st.chat_input("Ask about LifeSnaps")
question = question or st.session_state.pop("pending_question", None)
with chat:
    if not history and not question:
        with ui.card("empty"):
            ui.card_title("No questions yet", "Ask about steps, heart rate, sleep, activity trends or a "
                                              "participant ID. The suggestions on the right are a good start.")
    for index, message in enumerate(history):
        show_message(message, str(index))
    if question:
        user = {"role": "user", "content": question}
        show_message(user, "question")
        reply = answer(question)
        history.extend([user, reply])
        st.rerun()
