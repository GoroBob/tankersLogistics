"""dashboard/app.py — tankersLogistics monitoring dashboard.

Run from the project root:
    python dashboard/app.py

Reads data/simulation_output.csv produced by simulation/runner.py.
If the CSV is missing it runs the simulation first.

CSV columns used:
    tick, day, strait_open, loading_queue, transit_queue, transits_today,
    QUEUING, LOADING, WAITING_OUTBOUND, TRANSITING_OUT,
    ON_VOYAGE, TRANSITING_IN, WAITING_INBOUND, REPOSITIONING
"""

from __future__ import annotations

import os
import sys

# Path bootstrap — project root must be on sys.path for `import config`
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, Patch, State, dcc, html

import config
from analysis.barrels_delivered import run_analysis

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
_CSV = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "simulation_output.csv",
)

if not os.path.exists(_CSV):
    print(f"[dashboard] CSV not found — running simulation first …")
    from simulation.runner import run_simulation
    run_simulation()

df = pd.read_csv(_CSV)
df["strait_open"] = df["strait_open"].astype(str).str.lower() == "true"
TOTAL_TICKS = len(df)                          # 4 320 for default config

# Run barrels-delivered analysis once at startup
_analysis = run_analysis()

# ---------------------------------------------------------------------------
# Visual constants
# ---------------------------------------------------------------------------

# State column order (bottom → top of stack)
STATE_COLS = [
    "ON_VOYAGE",
    "QUEUING",
    "LOADING",
    "REPOSITIONING",
    "WAITING_OUTBOUND",
    "TRANSITING_OUT",
    "WAITING_INBOUND",
    "TRANSITING_IN",
]

# Colours — matches CLAUDE.md spec + extras for LOADING / REPOSITIONING
COLORS = {
    "QUEUING":          "#ffd700",   # yellow
    "LOADING":          "#ff9500",   # orange  (near terminal, same cluster)
    "WAITING_OUTBOUND": "#ff7f00",   # orange  (queued at strait entrance, outbound)
    "TRANSITING_OUT":   "#ff4444",   # red
    "ON_VOYAGE":        "#666666",   # grey
    "TRANSITING_IN":    "#4499ff",   # blue
    "WAITING_INBOUND":  "#99ddff",   # light blue (queued at strait entrance, inbound)
    "REPOSITIONING":    "#bb77ff",   # purple (near terminal, same cluster)
}

# Dark theme palette
BG_PAGE  = "#0d1117"
BG_CARD  = "#161b22"
BG_INSET = "#1c2128"
BORDER   = "#30363d"
TEXT     = "#c9d1d9"
MUTED    = "#8b949e"
ACCENT   = "#58a6ff"

# Tab styles
_TAB_STYLE = {
    "backgroundColor": BG_CARD,
    "color": MUTED,
    "border": f"1px solid {BORDER}",
    "borderBottom": "none",
    "padding": "6px 18px",
    "fontSize": "11px",
    "letterSpacing": "1.5px",
    "fontFamily": "'Courier New', monospace",
}
_TAB_SELECTED = {
    **_TAB_STYLE,
    "backgroundColor": BG_INSET,
    "color": ACCENT,
    "borderTop": f"2px solid {ACCENT}",
}

# ---------------------------------------------------------------------------
# Geography — representative map positions within lat 22–30 / lon 50–62
# ---------------------------------------------------------------------------

# Each state gets a base coordinate.  Individual tanker dots are placed at
# base + small random jitter so 300 dots don't overlap into a single pixel.
STATE_POS = {
    "QUEUING":          (27.0, 50.5),   # upper Gulf, loading-terminal cluster
    "LOADING":          (26.4, 50.9),   # same cluster, slight offset
    "REPOSITIONING":    (27.5, 51.3),   # same cluster, slight offset
    "WAITING_OUTBOUND": (26.5, 55.0),   # inside Gulf, queued at strait entrance
    "TRANSITING_OUT":   (26.1, 56.2),   # Strait of Hormuz, outbound lane
    "TRANSITING_IN":    (25.6, 56.9),   # Strait of Hormuz, inbound lane
    "WAITING_INBOUND":  (24.8, 58.0),   # Gulf of Oman side, queued at strait exit
    "ON_VOYAGE":        (22.8, 60.5),   # Gulf of Oman / Indian Ocean entry
}

_JITTER_RADIUS = 0.55    # degrees — spread within each cluster
_rng_map = np.random.default_rng(42)
_N = config.FLEET_SIZE
_JLAT = _rng_map.uniform(-_JITTER_RADIUS, _JITTER_RADIUS, _N)
_JLON = _rng_map.uniform(-_JITTER_RADIUS, _JITTER_RADIUS, _N)


# ---------------------------------------------------------------------------
# Figure builders — Simulation tab
# ---------------------------------------------------------------------------

def _map_traces(row: pd.Series) -> list:
    """One Scattergeo trace per state; dots jittered around state positions."""
    traces = []
    slot = 0
    for state in STATE_COLS:
        count = int(row[state])
        base_lat, base_lon = STATE_POS[state]

        if count > 0 and slot < _N:
            end = min(slot + count, _N)
            lats = base_lat + _JLAT[slot:end]
            lons = base_lon + _JLON[slot:end]
            slot = end
        else:
            lats, lons = [], []

        traces.append(go.Scattergeo(
            lat=lats, lon=lons,
            mode="markers",
            marker=dict(size=5, color=COLORS[state], opacity=0.82),
            name=state,
            showlegend=True,
            hovertemplate=f"<b>{state}</b>  {count}<extra></extra>",
        ))
    return traces


def build_map(tick: int = 0) -> go.Figure:
    row = df.iloc[tick]
    day = float(row["day"])
    strait = "OPEN ✓" if row["strait_open"] else "CLOSED ✗"

    fig = go.Figure(data=_map_traces(row))

    # Add a marker for the Strait of Hormuz chokepoint label
    fig.add_trace(go.Scattergeo(
        lat=[26.3], lon=[56.5],
        mode="text",
        text=["◆ Hormuz"],
        textfont=dict(color="#ffffff", size=9),
        showlegend=False,
        hoverinfo="skip",
    ))

    fig.update_layout(
        paper_bgcolor=BG_PAGE,
        margin=dict(t=44, b=4, l=4, r=4),
        height=400,
        title=dict(
            text=f"Day {day:.1f}  ·  Strait {strait}  ·  "
                 f"transit queue: {int(row['transit_queue'])}  "
                 f"  loading queue: {int(row['loading_queue'])}",
            font=dict(size=12, color=TEXT),
            x=0.02, y=0.98, xanchor="left",
        ),
        geo=dict(
            bgcolor=BG_PAGE,
            showland=True,    landcolor="#1c2128",
            showocean=True,   oceancolor="#0a0f1a",
            showcountries=True, countrycolor=BORDER,
            showcoastlines=True, coastlinecolor=BORDER,
            showlakes=False,
            showrivers=False,
            lataxis=dict(range=[22, 30]),
            lonaxis=dict(range=[50, 62]),
            projection_type="mercator",
        ),
        legend=dict(
            bgcolor=BG_INSET, bordercolor=BORDER, borderwidth=1,
            font=dict(color=TEXT, size=10),
            x=0.01, y=0.01, xanchor="left", yanchor="bottom",
            orientation="h",
        ),
    )
    return fig


def build_area_chart(tick: int = 0) -> go.Figure:
    cursor_day = float(df.iloc[tick]["day"])
    fig = go.Figure()

    for state in STATE_COLS:
        fig.add_trace(go.Scatter(
            x=df["day"], y=df[state],
            mode="lines",
            name=state,
            stackgroup="one",
            fillcolor=COLORS[state],
            line=dict(width=0, color=COLORS[state]),
            hovertemplate="%{y:.0f} " + state + "<extra></extra>",
        ))

    fig.update_layout(
        paper_bgcolor=BG_PAGE,
        plot_bgcolor=BG_CARD,
        font=dict(color=TEXT, size=11),
        margin=dict(t=12, b=40, l=52, r=16),
        height=280,
        hovermode="x unified",
        legend=dict(
            bgcolor=BG_INSET, bordercolor=BORDER, borderwidth=1,
            font=dict(color=TEXT, size=10),
            orientation="h", x=0, y=1.14,
            traceorder="normal",
        ),
        xaxis=dict(
            title="Day", gridcolor=BORDER, tickcolor=MUTED,
            linecolor=BORDER, zeroline=False,
            range=[0, config.SIM_DAYS],
        ),
        yaxis=dict(
            title="Tankers", gridcolor=BORDER, tickcolor=MUTED,
            linecolor=BORDER, zeroline=False,
        ),
        shapes=[
            # Disruption start — red dashed
            dict(
                type="line",
                x0=config.DISRUPTION_START_DAY, x1=config.DISRUPTION_START_DAY,
                y0=0, y1=1, yref="paper",
                line=dict(color="#ff4444", width=1.5, dash="dash"),
            ),
            # Disruption end — green dashed
            dict(
                type="line",
                x0=config.DISRUPTION_END_DAY, x1=config.DISRUPTION_END_DAY,
                y0=0, y1=1, yref="paper",
                line=dict(color="#44cc88", width=1.5, dash="dash"),
            ),
            # Slider cursor — white dotted
            dict(
                type="line",
                x0=cursor_day, x1=cursor_day,
                y0=0, y1=1, yref="paper",
                line=dict(color="#ffffff", width=1, dash="dot"),
            ),
        ],
        annotations=[
            dict(
                x=config.DISRUPTION_START_DAY, y=1, yref="paper",
                text="Closure", showarrow=False,
                font=dict(color="#ff4444", size=9),
                xanchor="left", yanchor="bottom",
            ),
            dict(
                x=config.DISRUPTION_END_DAY, y=1, yref="paper",
                text="Reopen", showarrow=False,
                font=dict(color="#44cc88", size=9),
                xanchor="left", yanchor="bottom",
            ),
        ],
    )
    return fig


# ---------------------------------------------------------------------------
# Figure builders — Oil Supply Recovery tab
# ---------------------------------------------------------------------------

def build_delivery_fig(a: dict) -> go.Figure:
    """Chart 1 — daily oil delivery to destination ports."""
    days         = a["days"]
    delivered_mb = a["delivered_mb"]
    smooth       = a["delivered_smooth"]
    baseline_mb  = a["baseline_mb"]
    z_day        = a["z_day"]
    z_relative   = a["z_relative"]
    reopening    = a["reopening_day"]

    fig = go.Figure()

    # Orange shortage fill: invisible baseline trace + fill down to min(delivered, baseline)
    shortage_top = [min(v, baseline_mb) for v in delivered_mb]
    fig.add_trace(go.Scatter(
        x=days, y=[baseline_mb] * len(days),
        line=dict(width=0),
        showlegend=False, hoverinfo="skip",
    ))
    fig.add_trace(go.Scatter(
        x=days, y=shortage_top,
        fill="tonexty",
        fillcolor="rgba(255, 165, 0, 0.35)",
        line=dict(width=0),
        name="Shortage gap",
        hovertemplate="Shortage gap<extra></extra>",
    ))

    # Grey dashed baseline
    fig.add_trace(go.Scatter(
        x=days, y=[baseline_mb] * len(days),
        mode="lines",
        line=dict(color="#888888", dash="dash", width=1.2),
        name=f"Baseline ({baseline_mb:.0f} Mb/d)",
        hoverinfo="skip",
    ))

    # Red 7-day smoothed delivery line
    fig.add_trace(go.Scatter(
        x=days, y=smooth,
        mode="lines",
        line=dict(color="#ff4444", width=1.8),
        name="Delivered (Mb/d, 7-day avg)",
        hovertemplate="Day %{x}: %{y:.2f} Mb/d<extra></extra>",
    ))

    shapes = [
        # Green vertical — reopening
        dict(type="line", x0=reopening, x1=reopening, y0=0, y1=1, yref="paper",
             line=dict(color="#44cc88", width=1.3, dash="dash")),
    ]
    annotations = [
        dict(x=reopening, y=0.97, yref="paper",
             text="Strait reopens", showarrow=False,
             font=dict(color="#44cc88", size=9),
             xanchor="left", yanchor="top"),
    ]

    if z_day is not None:
        shapes.append(
            dict(type="line", x0=z_day, x1=z_day, y0=0, y1=1, yref="paper",
                 line=dict(color=ACCENT, width=1.3, dash="dash")),
        )
        annotations.append(
            dict(x=z_day, y=0.20, yref="paper",
                 text=f"Z = {z_relative} days<br>80% recovery",
                 showarrow=False,
                 font=dict(color=ACCENT, size=9),
                 xanchor="left", yanchor="bottom"),
        )

    fig.update_layout(
        paper_bgcolor=BG_PAGE,
        plot_bgcolor=BG_CARD,
        font=dict(color=TEXT, size=11, family="'Courier New', monospace"),
        margin=dict(t=40, b=10, l=56, r=16),
        height=300,
        hovermode="x unified",
        title=dict(text="Daily oil delivery to destination ports",
                   font=dict(size=12, color=TEXT), x=0.01, xanchor="left"),
        legend=dict(bgcolor=BG_INSET, bordercolor=BORDER, borderwidth=1,
                    font=dict(color=TEXT, size=10),
                    orientation="h", x=0, y=1.18),
        xaxis=dict(title="Day (simulation)", gridcolor=BORDER, tickcolor=MUTED,
                   linecolor=BORDER, zeroline=False, range=[0, config.SIM_DAYS]),
        yaxis=dict(title="Mb/d", gridcolor=BORDER, tickcolor=MUTED,
                   linecolor=BORDER, zeroline=False, range=[0, 25]),
        shapes=shapes,
        annotations=annotations,
    )
    return fig


def build_deficit_fig(a: dict) -> go.Figure:
    """Chart 2 — cumulative oil supply deficit."""
    days      = a["days"]
    deficit   = a["cumulative_deficit_mb"]
    z_day     = a["z_day"]
    z_relative = a["z_relative"]
    reopening = a["reopening_day"]
    peak_day  = a["peak_day"]
    peak_val  = a["peak_deficit_mb"]
    repaid    = a["repaid_day"]

    neg_deficit = [-v for v in deficit]

    fig = go.Figure()

    # Blue filled area (negative values, fills below zero)
    fig.add_trace(go.Scatter(
        x=days, y=neg_deficit,
        fill="tozeroy",
        fillcolor="rgba(70, 130, 180, 0.55)",
        line=dict(color="#4682b4", width=1.2),
        name="Cumulative deficit",
        hovertemplate="Day %{x}: %{customdata:.0f} Mb deficit<extra></extra>",
        customdata=deficit,
    ))

    # Red dot at peak
    fig.add_trace(go.Scatter(
        x=[peak_day], y=[-peak_val],
        mode="markers",
        marker=dict(color="#ff4444", size=9, symbol="circle"),
        showlegend=False,
        hovertemplate=f"Peak: {peak_val:.0f} Mb<extra></extra>",
    ))

    annotations = [
        dict(x=peak_day, y=-peak_val,
             ax=peak_day + 10, ay=-peak_val * 0.75,
             xref="x", yref="y", axref="x", ayref="y",
             text=f"Peak: {peak_val:.0f} Mb",
             showarrow=True,
             arrowhead=2, arrowcolor="#ff4444", arrowwidth=1,
             font=dict(color="#ff4444", size=9)),
    ]

    shapes = [
        # Green vertical — reopening
        dict(type="line", x0=reopening, x1=reopening, y0=0, y1=1, yref="paper",
             line=dict(color="#44cc88", width=1.3, dash="dash")),
        # Zero baseline
        dict(type="line", x0=days[0], x1=days[-1], y0=0, y1=0,
             line=dict(color=TEXT, width=0.7)),
    ]

    if z_day is not None:
        shapes.append(
            dict(type="line", x0=z_day, x1=z_day, y0=0, y1=1, yref="paper",
                 line=dict(color=ACCENT, width=1.3, dash="dash")),
        )

    if repaid is not None:
        repaid_val = deficit[days.index(repaid)]
        fig.add_trace(go.Scatter(
            x=[repaid], y=[-repaid_val],
            mode="markers",
            marker=dict(color="#44cc88", size=9, symbol="circle"),
            showlegend=False,
            hovertemplate=f"Y — deficit repaid (day {repaid})<extra></extra>",
        ))
        annotations.append(
            dict(x=repaid, y=-repaid_val,
                 ax=repaid + 6, ay=-repaid_val - peak_val * 0.12,
                 xref="x", yref="y", axref="x", ayref="y",
                 text="Y — deficit repaid",
                 showarrow=True,
                 arrowhead=2, arrowcolor="#44cc88", arrowwidth=1,
                 font=dict(color="#44cc88", size=9)),
        )
    else:
        last_day = days[-1]
        last_val = deficit[-1]
        annotations.append(
            dict(x=last_day, y=-last_val,
                 ax=last_day - 30, ay=-last_val - peak_val * 0.10,
                 xref="x", yref="y", axref="x", ayref="y",
                 text="Y > 300 days",
                 showarrow=True,
                 arrowhead=2, arrowcolor="#44cc88", arrowwidth=1,
                 font=dict(color="#44cc88", size=9),
                 xanchor="right"),
        )

    fig.update_layout(
        paper_bgcolor=BG_PAGE,
        plot_bgcolor=BG_CARD,
        font=dict(color=TEXT, size=11, family="'Courier New', monospace"),
        margin=dict(t=40, b=40, l=56, r=16),
        height=280,
        hovermode="x unified",
        title=dict(text="Cumulative oil supply deficit",
                   font=dict(size=12, color=TEXT), x=0.01, xanchor="left"),
        legend=dict(bgcolor=BG_INSET, bordercolor=BORDER, borderwidth=1,
                    font=dict(color=TEXT, size=10),
                    orientation="h", x=0, y=1.18),
        xaxis=dict(title="Day (simulation)", gridcolor=BORDER, tickcolor=MUTED,
                   linecolor=BORDER, zeroline=False, range=[0, config.SIM_DAYS]),
        yaxis=dict(title="Mb", gridcolor=BORDER, tickcolor=MUTED,
                   linecolor=BORDER, zeroline=False),
        shapes=shapes,
        annotations=annotations,
    )
    return fig


# ---------------------------------------------------------------------------
# Slider marks — every 10 days; special labels at disruption events
# ---------------------------------------------------------------------------
_marks: dict = {}
for _d in range(0, config.SIM_DAYS + 1, 10):
    _tick = min(_d * 24, TOTAL_TICKS - 1)
    _marks[_tick] = {"label": str(_d), "style": {"color": MUTED, "fontSize": "10px"}}

for _day, _label, _col in [
    (config.DISRUPTION_START_DAY, f"▼{config.DISRUPTION_START_DAY}", "#ff4444"),
    (config.DISRUPTION_END_DAY,   f"▲{config.DISRUPTION_END_DAY}",   "#44cc88"),
]:
    _tick = min(_day * 24, TOTAL_TICKS - 1)
    _marks[_tick] = {"label": _label, "style": {"color": _col, "fontSize": "10px"}}


# ---------------------------------------------------------------------------
# Metric card helper
# ---------------------------------------------------------------------------

def _metric_card(label: str, value: str) -> html.Div:
    return html.Div([
        html.Div(label, style={
            "color": MUTED, "fontSize": "10px", "letterSpacing": "1.5px",
            "marginBottom": "6px",
        }),
        html.Div(value, style={
            "color": ACCENT, "fontSize": "22px", "fontWeight": "bold",
        }),
    ], style={
        "backgroundColor": BG_CARD, "border": f"1px solid {BORDER}",
        "borderRadius": "6px", "padding": "14px 20px",
        "flex": "1", "minWidth": "160px",
    })


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
app = Dash(__name__, title="tankersLogistics")

_a = _analysis   # alias for brevity
_z_label  = f"{_a['z_relative']} days" if _a["z_relative"] is not None else "not reached"
_pk_label = f"{_a['peak_deficit_mb']:.0f} Mb"

app.layout = html.Div(
    style={"backgroundColor": BG_PAGE, "minHeight": "100vh",
           "fontFamily": "'Courier New', monospace",
           "color": TEXT, "padding": "14px 18px"},
    children=[

        # ── Header ─────────────────────────────────────────────────────────
        html.Div([
            html.Span("tankersLogistics",
                      style={"color": ACCENT, "fontSize": "18px",
                             "fontWeight": "bold", "letterSpacing": "3px"}),
            html.Span("  ·  Strait of Hormuz crude-oil simulation",
                      style={"color": MUTED, "fontSize": "12px"}),
        ], style={"marginBottom": "14px"}),

        # ── Tabs ───────────────────────────────────────────────────────────
        dcc.Tabs(
            id="main-tabs",
            value="tab-sim",
            colors={"border": BORDER, "primary": ACCENT, "background": BG_CARD},
            style={"marginBottom": "0px"},
            children=[

                # ── Tab 1: Simulation ──────────────────────────────────────
                dcc.Tab(
                    label="SIMULATION",
                    value="tab-sim",
                    style=_TAB_STYLE,
                    selected_style=_TAB_SELECTED,
                    children=[
                        html.Div(style={"padding": "10px 0"}, children=[

                            # Map card
                            html.Div([
                                dcc.Graph(id="map-graph",
                                          figure=build_map(0),
                                          config={"displayModeBar": False}),

                                # Play button + timeline slider
                                html.Div([
                                    html.Button(
                                        "▶  Play", id="play-btn",
                                        n_clicks=0,
                                        style={
                                            "backgroundColor": BG_INSET, "color": ACCENT,
                                            "border": f"1px solid {BORDER}", "borderRadius": "4px",
                                            "padding": "4px 14px", "cursor": "pointer",
                                            "fontSize": "12px", "whiteSpace": "nowrap",
                                            "flexShrink": "0",
                                        },
                                    ),
                                    html.Div(
                                        dcc.Slider(
                                            id="tick-slider",
                                            min=0, max=TOTAL_TICKS - 1,
                                            step=1, value=0,
                                            marks=_marks,
                                            tooltip={"placement": "top", "always_visible": False},
                                            updatemode="drag",
                                        ),
                                        style={"flex": "1", "minWidth": "0"},
                                    ),
                                ], style={"display": "flex", "alignItems": "center",
                                          "gap": "12px", "padding": "6px 4px 0"}),

                            ], style={
                                "backgroundColor": BG_CARD, "border": f"1px solid {BORDER}",
                                "borderRadius": "6px", "padding": "10px",
                                "marginBottom": "10px",
                            }),

                            # Time-series card
                            html.Div([
                                html.Div("FLEET STATE OVER TIME",
                                         style={"color": MUTED, "fontSize": "10px",
                                                "letterSpacing": "1.5px", "marginBottom": "4px"}),
                                dcc.Graph(id="area-chart",
                                          figure=build_area_chart(0),
                                          config={"displayModeBar": False}),
                            ], style={
                                "backgroundColor": BG_CARD, "border": f"1px solid {BORDER}",
                                "borderRadius": "6px", "padding": "10px",
                            }),

                        ]),
                    ],
                ),

                # ── Tab 2: Oil Supply Recovery ─────────────────────────────
                dcc.Tab(
                    label="OIL SUPPLY RECOVERY",
                    value="tab-recovery",
                    style=_TAB_STYLE,
                    selected_style=_TAB_SELECTED,
                    children=[
                        html.Div(style={"padding": "10px 0"}, children=[

                            # Metric cards row
                            html.Div([
                                _metric_card("BASELINE FLOW", "17 Mb/d"),
                                _metric_card("Z — FLOW RECOVERY", _z_label),
                                _metric_card("PEAK DEFICIT", _pk_label),
                            ], style={
                                "display": "flex", "gap": "10px",
                                "flexWrap": "wrap", "marginBottom": "12px",
                            }),

                            # Chart 1 — Daily delivery
                            html.Div([
                                dcc.Graph(
                                    id="delivery-chart",
                                    figure=build_delivery_fig(_a),
                                    config={"displayModeBar": False},
                                ),
                            ], style={
                                "backgroundColor": BG_CARD, "border": f"1px solid {BORDER}",
                                "borderRadius": "6px", "padding": "10px",
                                "marginBottom": "10px",
                            }),

                            # Chart 2 — Cumulative deficit
                            html.Div([
                                dcc.Graph(
                                    id="deficit-chart",
                                    figure=build_deficit_fig(_a),
                                    config={"displayModeBar": False},
                                ),
                            ], style={
                                "backgroundColor": BG_CARD, "border": f"1px solid {BORDER}",
                                "borderRadius": "6px", "padding": "10px",
                            }),

                        ]),
                    ],
                ),
            ],
        ),

        # ── Hidden components (outside tabs — always in DOM for callbacks) ──
        dcc.Interval(id="anim-interval", interval=80, n_intervals=0, disabled=True),
        dcc.Store(id="is-playing", data=False),
    ],
)


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------

@app.callback(
    Output("is-playing", "data"),
    Output("play-btn", "children"),
    Output("anim-interval", "disabled"),
    Input("play-btn", "n_clicks"),
    State("is-playing", "data"),
    prevent_initial_call=True,
)
def toggle_play(_, is_playing):
    playing = not is_playing
    label   = "⏸  Pause" if playing else "▶  Play"
    return playing, label, not playing


@app.callback(
    Output("tick-slider", "value"),
    Input("anim-interval", "n_intervals"),
    State("tick-slider", "value"),
    prevent_initial_call=True,
)
def advance_slider(_, tick):
    # The interval is only enabled while playing, so no is_playing guard needed.
    nxt = tick + 24          # one simulated day per animation frame
    return 0 if nxt >= TOTAL_TICKS else nxt


@app.callback(
    Output("map-graph", "figure"),
    Output("area-chart", "figure"),
    Input("tick-slider", "value"),
    Input("anim-interval", "n_intervals"),
    prevent_initial_call=True,
)
def update_charts(tick, _):
    # Only patch the cursor line in the area chart — avoids resending 7200×8
    # data points on every animation frame.
    cursor_day = float(df.iloc[tick]["day"])
    area_patch = Patch()
    area_patch["layout"]["shapes"][2]["x0"] = cursor_day
    area_patch["layout"]["shapes"][2]["x1"] = cursor_day
    return build_map(tick), area_patch


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    port  = int(os.getenv("DASH_PORT", 8050))
    debug = os.getenv("DASH_DEBUG", "true").lower() == "true"
    app.run(debug=True, port=port, host="127.0.0.1")
