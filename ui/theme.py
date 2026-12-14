import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

INK = "#172334"
INK_MUTED = "#5A6677"
INK_SUBTLE = "#8A94A3"
LINE = "#DCE1E7"
SURFACE = "#FFFFFF"
CANVAS = "#F4F6F8"
TEAL = "#0B7F8A"
SERIES = ["#0FA3B1", "#3F5BA9", "#B87305"]

CSS = """
<style>
[data-testid="stMainBlockContainer"] { padding-top: 2.25rem; padding-bottom: 4rem; max-width: 1320px; }
[data-testid="stHeader"] { background: transparent; }
h1 { letter-spacing: -0.01em; }
[data-testid="stCaptionContainer"], .stCaption { color: #5A6677; }

[class*="st-key-card"] { background: #FFFFFF; border-radius: 8px; }
[data-testid="stMetric"] { background: #FFFFFF; border-radius: 8px; padding: 14px 16px; }
[data-testid="stMetricLabel"] p { color: #5A6677; font-size: 13px; }
[data-testid="stMetricDelta"] { font-size: 12px; }

[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding-top: 1.25rem; }
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] { padding: 6px 10px; border-radius: 6px; }
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] p { color: #C9D2DE; font-size: 14px; }
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"]:hover { background: #17304F; }
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"][aria-current="page"] { background: #17304F; }
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"][aria-current="page"] p { color: #FFFFFF; font-weight: 500; }
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { color: #A7B3C4; font-size: 12px; }

.nx-brand { display: flex; align-items: center; gap: 10px; margin: 0 0 22px 2px; }
.nx-brand-mark { width: 28px; height: 28px; border-radius: 6px; background: #0FA3B1; display: grid; place-items: center; }
.nx-brand-name { color: #FFFFFF; font-weight: 600; font-size: 17px; line-height: 1.1; }
.nx-brand-sub { color: #A7B3C4; font-size: 12px; line-height: 1.3; }
.nx-side-note { color: #A7B3C4; font-size: 12px; line-height: 1.45; margin-top: 18px; padding-top: 14px; border-top: 1px solid #2A4266; }

[class*="st-key-sparql_editor"] textarea { font-family: "IBM Plex Mono", Consolas, monospace; font-size: 13px; line-height: 1.55; }
.nx-header-desc { color: #5A6677; font-size: 14px; margin: -6px 0 4px 0; max-width: 760px; }
.nx-card-title { font-weight: 600; font-size: 15px; color: #172334; margin: 0 0 2px 0; }
.nx-card-sub { color: #5A6677; font-size: 13px; margin: 0 0 10px 0; }
.nx-muted { color: #5A6677; font-size: 13px; }
.nx-mono { font-family: "IBM Plex Mono", Consolas, monospace; font-size: 13px; overflow-wrap: anywhere; }

.nx-badge { display: inline-flex; align-items: center; gap: 6px; padding: 2px 10px; border-radius: 999px;
            font-size: 12px; font-weight: 500; line-height: 20px; white-space: nowrap; }
.nx-icon { font-family: "Material Symbols Rounded"; font-weight: 400; font-style: normal; line-height: 1;
           letter-spacing: normal; text-transform: none; white-space: nowrap; direction: ltr;
           -webkit-font-feature-settings: "liga"; font-feature-settings: "liga"; -webkit-font-smoothing: antialiased; }
.nx-success { background: #E2F3F4; color: #09646D; }
.nx-warning { background: #FDF0D8; color: #7A4C00; }
.nx-error { background: #F9E4E1; color: #B4362A; }
.nx-neutral { background: #EEF1F4; color: #5A6677; }

.nx-stepper { display: flex; gap: 0; background: #FFFFFF; border: 1px solid #DCE1E7; border-radius: 8px; margin: 6px 0 18px 0; }
.nx-step { flex: 1; display: flex; gap: 12px; align-items: flex-start; padding: 14px 18px; border-right: 1px solid #DCE1E7; }
.nx-step:last-child { border-right: none; }
.nx-step-dot { flex: none; width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center;
               font-size: 13px; font-weight: 600; border: 1.5px solid #C5CDD6; color: #5A6677; background: #FFFFFF; }
.nx-step.done .nx-step-dot { background: #0B7F8A; border-color: #0B7F8A; color: #FFFFFF; }
.nx-step.current .nx-step-dot { border-color: #0B7F8A; color: #0B7F8A; box-shadow: 0 0 0 3px #E2F3F4; }
.nx-step-title { font-weight: 600; font-size: 14px; color: #172334; }
.nx-step.todo .nx-step-title { color: #5A6677; }
.nx-step-detail { font-size: 12px; color: #5A6677; margin-top: 2px; }

.nx-track { display: flex; align-items: stretch; gap: 0; margin: 4px 0 6px 0; }
.nx-stage { flex: 1; background: #FFFFFF; border: 1px solid #DCE1E7; border-radius: 8px; padding: 14px 16px; min-width: 0; }
.nx-stage-name { font-weight: 600; font-size: 14px; color: #172334; }
.nx-stage-role { font-size: 12px; color: #5A6677; margin: 2px 0 12px 0; min-height: 32px; }
.nx-stage-row { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; padding: 3px 0; border-top: 1px solid #EEF1F4; }
.nx-stage-row span:first-child { color: #5A6677; }
.nx-stage-row span:last-child { color: #172334; font-weight: 500; font-variant-numeric: tabular-nums; }
.nx-stage-note { margin-top: 10px; font-size: 12px; background: #FDF0D8; color: #7A4C00; border-radius: 6px; padding: 6px 8px; }
.nx-stage-time { margin-top: 10px; font-size: 12px; color: #8A94A3; }
.nx-chevron { flex: none; width: 22px; display: grid; place-items: center; color: #8A94A3; }

.nx-kv { margin: 4px 0 !important; padding: 0 !important; display: grid; grid-template-columns: max-content 1fr; gap: 6px 16px; font-size: 13px; margin: 4px 0; }
.nx-kv dt { color: #5A6677; }
.nx-kv dd { margin: 0; color: #172334; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }

.nx-list { margin: 0 !important; padding: 0 !important; list-style: none; }
.nx-list li { margin: 0 !important; }
[class*="st-key-suggest_"] button { justify-content: flex-start; text-align: left; }
[class*="st-key-suggest_"] button > div { justify-content: flex-start; width: 100%; }
[class*="st-key-suggest_"] button p { text-align: left; }
.nx-list li { display: flex; gap: 10px; padding: 9px 0; border-top: 1px solid #EEF1F4; font-size: 13px; color: #172334; }
.nx-list li:first-child { border-top: none; }
.nx-list .nx-n { flex: none; width: 20px; height: 20px; border-radius: 50%; background: #EEF1F4; color: #5A6677;
                 display: grid; place-items: center; font-size: 11px; font-weight: 600; }

.nx-answer-figures { border: 1px solid #DCE1E7; border-radius: 8px; padding: 12px 14px; background: #F4F6F8; margin-top: 10px; }
</style>
"""


def apply() -> None:
    st.html(CSS)
    template = go.layout.Template(pio.templates["plotly_white"])
    template.layout.update(
        font=dict(family="IBM Plex Sans, Segoe UI, sans-serif", size=12, color=INK_MUTED),
        colorway=SERIES,
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        margin=dict(l=8, r=8, t=8, b=8),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=LINE, font=dict(color=INK, size=12)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title_text="",
                    font=dict(color=INK_MUTED)),
        xaxis=dict(showgrid=False, linecolor=LINE, ticks="outside", tickcolor=LINE, zeroline=False),
        yaxis=dict(gridcolor="#EEF1F4", zeroline=False, linecolor=LINE, tickformat=","),
        bargap=0.25,
    )
    pio.templates["noesis"] = template
    pio.templates.default = "noesis"
