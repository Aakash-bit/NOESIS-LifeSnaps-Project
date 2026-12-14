from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from ui.theme import INK, INK_MUTED, INK_SUBTLE, SERIES, SURFACE

CONFIG = {"displayModeBar": False, "responsive": True}


def _axis_title(fig: go.Figure, title: str) -> go.Figure:
    fig.update_layout(yaxis_title=dict(text=title, font=dict(size=12, color=INK_MUTED)))
    return fig


def _time_axis(time_kind: str) -> dict:
    if time_kind == "day":
        return dict(title=dict(text="Day number", font=dict(size=12, color=INK_MUTED)))
    return dict(tickformat="%-d %b", hoverformat="%-d %b %Y")


def bars(frame: pd.DataFrame, x: str, y: str, label: str, time_kind: str, threshold: float | None = None,
         height: int = 280) -> go.Figure:
    data = frame.dropna(subset=[y])
    hover = "%{x}<br>%{y:,.0f} " + label.lower() + "<extra></extra>"
    fig = go.Figure()
    if threshold is None:
        fig.add_bar(x=data[x], y=data[y], name=label, marker=dict(color=SERIES[0], cornerradius=4),
                    hovertemplate=hover, showlegend=False)
    else:
        low = data[y] < threshold
        fig.add_bar(x=data.loc[~low, x], y=data.loc[~low, y], name=f"{threshold:,.0f} {label.lower()} or more",
                    marker=dict(color=SERIES[0], cornerradius=4), hovertemplate=hover)
        fig.add_bar(x=data.loc[low, x], y=data.loc[low, y], name=f"Under {threshold:,.0f}",
                    marker=dict(color=SERIES[2], cornerradius=4), hovertemplate=hover)
    if not data.empty:
        peak = data.loc[data[y].idxmax()]
        if time_kind == "day":
            text = f"Day {peak[x]}, {peak[y]:,.0f}"
        else:
            hour = f", {peak[x]:%H:%M}" if peak[x].hour else ""
            text = f"{peak[x].day} {peak[x]:%b}{hour}, {peak[y]:,.0f}"
        fig.add_annotation(x=peak[x], y=peak[y], text=text, showarrow=False, yshift=12,
                           font=dict(size=12, color=INK))
    fig.update_layout(height=height, barmode="overlay", xaxis=_time_axis(time_kind),
                      yaxis=dict(rangemode="tozero"))
    return _axis_title(fig, label)


def line(frame: pd.DataFrame, x: str, y: str, label: str, time_kind: str, color: str = SERIES[1],
         height: int = 220) -> go.Figure:
    data = frame.dropna(subset=[y]).sort_values(x)
    fig = go.Figure()
    mode = "markers" if data[x].duplicated().any() else "lines+markers" if len(data) <= 90 else "lines"
    fig.add_scatter(x=data[x], y=data[y], mode=mode,
                    line=dict(color=color, width=2), marker=dict(size=6, color=color, line=dict(width=2, color="#FFFFFF")),
                    connectgaps=False, hovertemplate="%{x}<br>%{y:,.2f}<extra></extra>", name=label)
    fig.update_layout(height=height, showlegend=False, xaxis=_time_axis(time_kind))
    return _axis_title(fig, label)


def missing_bars(missing: pd.Series, height: int | None = None) -> go.Figure:
    data = missing.sort_values()
    colors = [SERIES[2] if v > 50 else SERIES[0] for v in data.values]
    fig = go.Figure(go.Bar(
        x=data.values, y=data.index, orientation="h", marker=dict(color=colors, cornerradius=4),
        text=[f"{v:.0f}%" for v in data.values], textposition="outside", cliponaxis=False,
        textfont=dict(color=INK, size=12), hovertemplate="%{y}: %{x:.1f}% missing<extra></extra>"))
    fig.update_layout(height=height or max(160, 34 * len(data) + 30), showlegend=False,
                      xaxis=dict(range=[0, 112], showticklabels=False, showgrid=False, ticks="", zeroline=False),
                      yaxis=dict(gridcolor="rgba(0,0,0,0)", tickfont=dict(color=INK), ticksuffix="  "),
                      margin=dict(l=8, r=24, t=4, b=4), bargap=0.35)
    return fig


def horizontal_counts(frame: pd.DataFrame, label: str, value: str) -> go.Figure:
    data = frame.sort_values(value)
    fig = go.Figure(go.Bar(
        x=data[value], y=data[label], orientation="h", marker=dict(color=SERIES[0], cornerradius=4),
        text=[f"{v:,}" for v in data[value]], textposition="outside", cliponaxis=False,
        textfont=dict(color=INK, size=12), hovertemplate="%{y}: %{x:,}<extra></extra>"))
    fig.update_layout(height=max(180, 30 * len(data) + 30), showlegend=False,
                      xaxis=dict(showticklabels=False, showgrid=False, ticks="", zeroline=False),
                      yaxis=dict(gridcolor="rgba(0,0,0,0)", tickfont=dict(color=INK, family="IBM Plex Mono, monospace"),
                                 ticksuffix="  "),
                      margin=dict(l=8, r=48, t=4, b=4), bargap=0.3)
    return fig


NODE_STYLES = {
    "record": ("Record", dict(symbol="circle", size=22, color=SERIES[0], line=dict(color=SURFACE, width=2))),
    "participant": ("Participant", dict(symbol="circle", size=18, color=SERIES[1], line=dict(color=SURFACE, width=2))),
    "class": ("Class", dict(symbol="diamond", size=14, color=SURFACE, line=dict(color=SERIES[1], width=2))),
    "resource": ("Other resource", dict(symbol="circle", size=13, color=SURFACE, line=dict(color=INK_SUBTLE, width=1.5))),
    "member": ("Measurement", dict(symbol="circle", size=14, color=SURFACE, line=dict(color=SERIES[0], width=2))),
    "literal": ("Value", dict(symbol="square", size=11, color="#EEF1F4", line=dict(color="#B8C0CA", width=1))),
}
MONO = "IBM Plex Mono, monospace"


def _spread(count: int, span: float) -> list[float]:
    if count <= 1:
        return [0.0] * count
    step = span / (count - 1)
    return [span / 2 - i * step for i in range(count)]


def record_graph(links: dict, record_text: str, participant_text) -> go.Figure:
    members = links["members"]
    value_rows = sum(max(1, len(m["values"])) for m in members)
    around_span = max((len(links["around"]) - 1) * 1.25, (value_rows - 1) * 0.9)
    extent = max(around_span, value_rows - 1, 0)
    value_y = _spread(value_rows, value_rows - 1)
    around_y = _spread(len(links["around"]), around_span)
    member_x, value_x, label_x = 2, 3.6, 3.0
    nodes, arrows, labels = [], [], []

    def node(kind, x, y, text, position, hover):
        nodes.append(dict(kind=kind, x=x, y=y, text=text, position=position, hover=hover))
        return (x, y, NODE_STYLES[kind][1]["size"])

    def label(x, y, text, mono=True, **extra):
        labels.append(dict(x=x, y=y, text=text, mono=mono, **extra))

    record = node("record", 1, 0, "", "top center", links["iri"])
    label(1, 0, record_text.replace(", ", "<br>"), mono=False, yshift=18 + 8 * record_text.count(", "), size=12.5)
    for item, y in zip(links["around"], around_y):
        text = participant_text(item["text"]) if item["kind"] == "participant" else item["text"]
        other = node(item["kind"], 0, y, text, "middle left", item["iri"] or f"Literal {item['text']}")
        arrows.append((record, other) if item["outgoing"] else (other, record))
        label(0.42, y * 0.58, item["predicate"])
    row = 0
    for index, member in enumerate(members):
        count = max(1, len(member["values"]))
        ys = value_y[row:row + count]
        row += count
        details = "<br>".join(f"{p}: {v}" for p, v in member["details"])
        point = node("member", member_x, sum(ys) / len(ys), "", "top center",
                     member["iri"] + (f"<br>{details}" if details else ""))
        label(member_x, point[1], member["text"], mono=False, xanchor="left", xshift=11, size=12)
        arrows.append((record, point))
        if index == 0 and links.get("member_predicate"):
            label(1.5, point[1] / 2 + 0.4, links["member_predicate"])
        share = (label_x - member_x) / (value_x - member_x)
        for (predicate, value), y in zip(member["values"], ys):
            leaf = node("literal", value_x, y, value, "middle right", f"{predicate}: {value}")
            arrows.append((point, leaf))
            label(label_x, point[1] + (y - point[1]) * share, predicate)

    fig = go.Figure()
    for kind, (name, marker) in NODE_STYLES.items():
        group = [n for n in nodes if n["kind"] == kind]
        if group:
            fig.add_trace(go.Scatter(
                x=[n["x"] for n in group], y=[n["y"] for n in group], mode="markers+text", name=name,
                marker=marker, text=[n["text"] for n in group], textposition=[n["position"] for n in group],
                textfont=dict(color=INK, size=12), hovertext=[n["hover"] for n in group], hoverinfo="text",
                cliponaxis=False))
    for (x0, y0, s0), (x1, y1, s1) in arrows:
        fig.add_annotation(x=x1, y=y1, ax=x0, ay=y0, xref="x", yref="y", axref="x", ayref="y", text="",
                           showarrow=True, arrowhead=2, arrowsize=0.9, arrowwidth=1.2, arrowcolor="#AEB7C2",
                           standoff=s1 / 2 + 2, startstandoff=s0 / 2 + 2)
    for item in labels:
        mono, size = item.pop("mono"), item.pop("size", 10.5)
        fig.add_annotation(showarrow=False, bgcolor="rgba(255,255,255,0.9)", borderpad=1,
                           font=dict(family=MONO if mono else None, size=size, color=INK_MUTED if mono else INK),
                           **item)
    fig.update_layout(
        height=max(380, 36 * (extent + 1) + 110), margin=dict(l=8, r=8, t=40, b=8), hovermode="closest",
        legend=dict(orientation="h", x=0, y=1.02, xanchor="left", yanchor="bottom", font=dict(color=INK_MUTED)),
        xaxis=dict(range=[-0.95, 4.3], visible=False, fixedrange=True),
        yaxis=dict(range=[-extent / 2 - 0.9, extent / 2 + 0.9], visible=False, fixedrange=True))
    return fig
