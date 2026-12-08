"""Altair charts for the dashboard. Each function takes the output of a
dashboard.metrics function and returns a chart; nothing is computed here
beyond display labels."""

from __future__ import annotations

import altair as alt
import pandas as pd

from dashboard.labels import (
    DIRECTION_COLORS,
    DIRECTION_STACK_RANK,
    DIRECTIONS,
    commodity_label,
    direction_label,
    event_label,
)


_DIRECTION_SCALE = alt.Scale(
    domain=[direction_label(code) for code in DIRECTIONS],
    range=[DIRECTION_COLORS[code] for code in DIRECTIONS],
)

_SIGN_SCALE = alt.Scale(
    domain=["Positive", "Zero", "Negative"],
    range=[DIRECTION_COLORS["BULLISH"], DIRECTION_COLORS["NEUTRAL"], DIRECTION_COLORS["BEARISH"]],
)

_BAR_WIDTH = {"day": pd.Timedelta(hours=19), "week": pd.Timedelta(days=6)}
_PERIOD_TITLE = {"day": "Day", "week": "Week of"}
# No ticks closer than one period: a few days of data would otherwise get hourly ticks.
_TICK_STEP_MS = {"day": 86_400_000, "week": 7 * 86_400_000}
_SENTIMENT_DOMAIN = [-2, 2]

# Streamlit fits the whole chart, axes and legend included, into the given
# height: leave room for them on top of one row per bar.
_ROW = 32
_AXIS_ROOM = 60
_LEGEND_ROOM = 40


def _time_axis(periods: pd.Series, granularity: str) -> alt.Axis:
    """Weeks start on Monday, but Vega-Lite puts week ticks on Sundays: tick each week
    start explicitly. Days only need ticks no closer than a day."""
    if granularity == "week":
        starts = sorted(pd.to_datetime(periods).dropna().unique())
        values = [alt.DateTime(year=t.year, month=t.month, date=t.day) for t in map(pd.Timestamp, starts)]
        return alt.Axis(format="%d %b", grid=False, values=values)
    return alt.Axis(format="%d %b", grid=False, tickMinStep=_TICK_STEP_MS[granularity])


def _direction_color(title="Expected direction"):
    return alt.Color(
        "direction_label:N",
        title=title,
        scale=_DIRECTION_SCALE,
        legend=alt.Legend(orient="top", direction="horizontal", title=None),
    )


def _with_direction(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.assign(
        direction_label=frame["direction"].map(direction_label),
        stack_rank=frame["direction"].map(DIRECTION_STACK_RANK).fillna(1).astype(int),
    )


def articles_over_time(counts: pd.DataFrame, granularity: str) -> alt.Chart:
    """Stacked bars: articles per day or week, split by expected direction.

    Each bar spans its whole period on a real time axis, so the stack offsets
    are worked out here (Vega-Lite does not stack ranged bars)."""
    frame = _with_direction(counts)
    frame = frame.assign(
        period=pd.to_datetime(frame["period"]),
        articles=frame["articles"].astype(int),
    ).sort_values(["period", "stack_rank"])
    frame["period_end"] = frame["period"] + _BAR_WIDTH[granularity]
    frame["top"] = frame.groupby("period")["articles"].cumsum()
    frame["bottom"] = frame["top"] - frame["articles"]
    return (
        alt.Chart(frame)
        .mark_bar()
        .encode(
            x=alt.X("period:T", title=None, axis=_time_axis(frame["period"], granularity)),
            x2="period_end:T",
            y=alt.Y("bottom:Q", title="Articles", axis=alt.Axis(tickMinStep=1)),
            y2="top:Q",
            color=_direction_color(),
            tooltip=[
                alt.Tooltip("period:T", title=_PERIOD_TITLE[granularity], format="%a %d %b %Y"),
                alt.Tooltip("direction_label:N", title="Direction"),
                alt.Tooltip("articles:Q", title="Articles"),
            ],
        )
        .properties(height=260)
    )


def net_sentiment_by_commodity(net: pd.DataFrame) -> alt.LayerChart:
    """Diverging bars from zero, one per commodity, on a fixed -2..+2 scale."""
    frame = net.assign(
        commodity_label=[
            f"{commodity_label(code)} ({count})"
            for code, count in zip(net["commodity"], net["articles"])
        ],
        sign=pd.cut(
            net["net_sentiment"].astype(float),
            bins=[-float("inf"), -1e-9, 1e-9, float("inf")],
            labels=["Negative", "Zero", "Positive"],
        ).astype(str),
    )
    y = alt.Y(
        "commodity_label:N",
        title=None,
        sort=alt.EncodingSortField("net_sentiment", order="descending"),
        axis=alt.Axis(labelLimit=220),
    )
    bars = (
        alt.Chart(frame)
        .mark_bar(height={"band": 0.7})
        .encode(
            x=alt.X(
                "net_sentiment:Q",
                title="Net sentiment (-2 bearish to +2 bullish)",
                scale=alt.Scale(domain=_SENTIMENT_DOMAIN),
            ),
            y=y,
            color=alt.Color("sign:N", scale=_SIGN_SCALE, legend=None),
            tooltip=[
                alt.Tooltip("commodity_label:N", title="Commodity (articles)"),
                alt.Tooltip("net_sentiment:Q", title="Net sentiment", format="+.2f"),
                alt.Tooltip("bullish:Q", title="Bullish"),
                alt.Tooltip("neutral:Q", title="Neutral"),
                alt.Tooltip("bearish:Q", title="Bearish"),
            ],
        )
    )
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(strokeWidth=1, opacity=0.5).encode(x="x:Q")
    return (bars + zero).properties(height=_ROW * max(len(frame), 2) + _AXIS_ROOM)


def event_types(counts: pd.DataFrame) -> alt.Chart:
    """Horizontal stacked bars: articles per event type, split by direction."""
    frame = _with_direction(counts).assign(
        event_label=counts["event_type"].map(event_label),
        articles=counts["articles"].astype(int),
    )
    return (
        alt.Chart(frame)
        .mark_bar(height={"band": 0.7})
        .encode(
            x=alt.X("articles:Q", title="Articles", stack="zero", axis=alt.Axis(tickMinStep=1)),
            y=alt.Y(
                "event_label:N",
                title=None,
                sort=alt.EncodingSortField("articles", op="sum", order="descending"),
            ),
            color=_direction_color(),
            order=alt.Order("stack_rank:Q"),
            tooltip=[
                alt.Tooltip("event_label:N", title="Event type"),
                alt.Tooltip("direction_label:N", title="Direction"),
                alt.Tooltip("articles:Q", title="Articles"),
            ],
        )
        .properties(height=_ROW * max(frame["event_label"].nunique(), 2) + _AXIS_ROOM + _LEGEND_ROOM)
    )


def net_sentiment_over_time(series: pd.DataFrame, granularity: str) -> alt.LayerChart:
    """One line on a fixed -2..+2 scale, with a point per period."""
    frame = series.assign(period=pd.to_datetime(series["period"]))
    base = alt.Chart(frame).encode(
        x=alt.X("period:T", title=None, axis=_time_axis(frame["period"], granularity)),
        y=alt.Y(
            "net_sentiment:Q",
            title="Net sentiment",
            scale=alt.Scale(domain=_SENTIMENT_DOMAIN),
        ),
        tooltip=[
            alt.Tooltip("period:T", title=_PERIOD_TITLE[granularity], format="%a %d %b %Y"),
            alt.Tooltip("net_sentiment:Q", title="Net sentiment", format="+.2f"),
            alt.Tooltip("articles:Q", title="Articles"),
            alt.Tooltip("bullish:Q", title="Bullish"),
            alt.Tooltip("bearish:Q", title="Bearish"),
        ],
    )
    color = DIRECTION_COLORS["BULLISH"]
    line = base.mark_line(strokeWidth=2, color=color)
    points = base.mark_point(size=70, filled=True, color=color, opacity=1)
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(strokeWidth=1, opacity=0.5).encode(y="y:Q")
    return (zero + line + points).properties(height=240)
