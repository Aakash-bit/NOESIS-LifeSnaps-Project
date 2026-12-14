from __future__ import annotations

from datetime import datetime
from html import escape

import pandas as pd
import streamlit as st

ICONS = {"success": "check", "warning": "priority_high", "error": "close", "neutral": "radio_button_unchecked"}


def icon(name: str, size: int = 14) -> str:
    return f'<span class="nx-icon" style="font-size:{size}px">{name}</span>'


def badge(label: str, tone: str = "neutral") -> str:
    return f'<span class="nx-badge nx-{tone}">{icon(ICONS[tone], 13)}{escape(label)}</span>'


def show_badge(label: str, tone: str = "neutral", note: str | None = None) -> None:
    extra = f' <span class="nx-muted" style="margin-left:8px">{escape(note)}</span>' if note else ""
    st.html(f"<div>{badge(label, tone)}{extra}</div>")


def number(value, digits: int = 0) -> str:
    if value is None:
        return "Not available"
    return f"{value:,.{digits}f}"


def size(n_bytes) -> str:
    if not n_bytes:
        return "Not available"
    units = ["bytes", "KB", "MB", "GB"]
    value, unit = float(n_bytes), 0
    while value >= 1000 and unit < len(units) - 1:
        value, unit = value / 1000, unit + 1
    return f"{value:,.0f} {units[unit]}" if unit else f"{int(value)} bytes"


def when(moment: datetime | str | None) -> str:
    if moment is None:
        return "Not available"
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment)
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return f"{moment.day} {moment:%b %Y} at {moment:%H:%M}"


def day(moment) -> str:
    return f"{moment.day} {moment:%b %Y}"


def table_height(rows: int, limit: int = 420) -> int:
    return min(36 + 31 * max(rows, 1), limit)


def number_format(values: pd.Series, decimals: int = 1) -> str:
    values = values.dropna()
    whole = values.empty or bool((values % 1 == 0).all())
    return "%,d" if whole else f"%,.{decimals}f"


def number_columns(frame: pd.DataFrame) -> dict:
    numeric = [c for c in frame.columns
               if pd.api.types.is_numeric_dtype(frame[c]) and not pd.api.types.is_bool_dtype(frame[c])]
    return {c: st.column_config.NumberColumn(c, format=number_format(frame[c], 2)) for c in numeric}


def page_header(title: str, description: str | None = None):
    left, right = st.columns([3, 2], vertical_alignment="bottom")
    with left:
        st.title(title, anchor=False)
        if description:
            st.html(f'<p class="nx-header-desc">{escape(description)}</p>')
    return right


def card(key: str):
    return st.container(border=True, key=f"card_{key}")


def card_title(title: str, subtitle: str | None = None) -> None:
    sub = f'<p class="nx-card-sub">{escape(subtitle)}</p>' if subtitle else ""
    st.html(f'<p class="nx-card-title">{escape(title)}</p>{sub}')


def key_values(rows: list[tuple[str, str]], mono_keys: tuple[str, ...] = ()) -> None:
    mono = ' class="nx-mono"'
    items = "".join(f"<dt>{escape(k)}</dt><dd{mono if k in mono_keys else ''}>{escape(str(v))}</dd>"
                    for k, v in rows)
    st.html(f'<dl class="nx-kv">{items}</dl>')


def numbered_list(items: list[str]) -> None:
    rows = "".join(f'<li><span class="nx-n">{i}</span><span>{escape(text)}</span></li>'
                   for i, text in enumerate(items, start=1))
    st.html(f'<ul class="nx-list">{rows}</ul>')


def stepper(steps: list[tuple[str, str]], current: int) -> None:
    parts = []
    for index, (title, detail) in enumerate(steps, start=1):
        state = "done" if index < current else "current" if index == current else "todo"
        mark = icon("check", 16) if state == "done" else str(index)
        parts.append(
            f'<div class="nx-step {state}"><div class="nx-step-dot">{mark}</div>'
            f'<div><div class="nx-step-title">{escape(title)}</div>'
            f'<div class="nx-step-detail">{escape(detail)}</div></div></div>')
    st.html(f'<div class="nx-stepper">{"".join(parts)}</div>')


def layer_track(stages: list[dict]) -> None:
    parts = []
    for index, stage in enumerate(stages):
        rows = "".join(f'<div class="nx-stage-row"><span>{escape(label)}</span><span>{escape(value)}</span></div>'
                       for label, value in stage["rows"])
        note = f'<div class="nx-stage-note">{escape(stage["note"])}</div>' if stage.get("note") else ""
        stamp = f'<div class="nx-stage-time">{escape(stage["time"])}</div>' if stage.get("time") else ""
        parts.append(
            f'<div class="nx-stage"><div class="nx-stage-name">{escape(stage["name"])}</div>'
            f'<div class="nx-stage-role">{escape(stage["role"])}</div>{rows}{note}{stamp}</div>')
        if index < len(stages) - 1:
            parts.append(f'<div class="nx-chevron">{icon("chevron_right", 18)}</div>')
    st.html(f'<div class="nx-track">{"".join(parts)}</div>')
