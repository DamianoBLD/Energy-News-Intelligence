"""Select the articles a question asks for and compute the numbers.

Pure code on the stored annotations, with the dashboard's own functions:
the language model reads these facts but never produces them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from assistant.llm import Intent
from dashboard import metrics
from dashboard.labels import commodity_label, direction_label, event_label

MAX_SOURCES = 6
MAX_ARTICLE_SOURCES = 8
MAX_PERIODS = 10
MAX_REASON_CHARS = 220

# Which chart goes with which kind of question.
CHART_FOR_TOPIC = {
    "SUMMARY": "volume",
    "SENTIMENT_TREND": "trend",
    "COMPARE_COMMODITIES": "commodities",
    "EVENTS": "events",
}


@dataclass
class Source:
    number: int
    published: pd.Timestamp | None
    source: str
    title: str
    url: str
    commodity: str
    direction: str
    intensity: int


@dataclass
class Facts:
    intent: Intent
    today: date
    start: date | None
    end: date | None
    rows: pd.DataFrame
    totals: dict
    lines: list[str] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    source_lines: list[str] = field(default_factory=list)
    latest: date | None = None
    granularity: str = "day"

    @property
    def articles(self) -> int:
        return len(self.rows)

    @property
    def chart(self) -> str | None:
        if self.rows.empty:
            return None
        return CHART_FOR_TOPIC.get(self.intent.topic)

    def text(self) -> str:
        parts = list(self.lines)
        if self.source_lines:
            parts += ["", "Articles:"] + self.source_lines
        return "\n".join(parts)


def period_bounds(period: str, today: date) -> tuple[date | None, date | None]:
    """UTC days, both ends included."""
    if period == "TODAY":
        return today, today
    if period == "YESTERDAY":
        yesterday = today - timedelta(days=1)
        return yesterday, yesterday
    if period == "LAST_7_DAYS":
        return today - timedelta(days=6), today
    if period == "LAST_30_DAYS":
        return today - timedelta(days=29), today
    return None, None


def build_facts(frame: pd.DataFrame, intent: Intent, today: date) -> Facts:
    """`frame` is one annotation run, shaped like dashboard.data.COLUMNS."""
    dates = frame["published_at"].dropna()
    latest = dates.max().date() if len(dates) else None
    start, end = period_bounds(intent.period, today)

    if intent.topic == "DATASET":
        return _dataset_facts(frame, intent, today, latest)

    rows = metrics.apply_filters(frame, start=start, end=end, commodities=intent.commodities)
    if intent.direction != "ANY":
        rows = rows[rows["direction"] == intent.direction]
    if intent.event_types:
        rows = rows[rows["event_type"].isin(intent.event_types)]
    if intent.keywords:
        text = rows["title"] + " " + rows["summary"]
        found = pd.Series(False, index=rows.index)
        for keyword in intent.keywords:
            found |= text.str.contains(keyword, case=False, regex=False)
        rows = rows[found]

    facts = Facts(
        intent=intent,
        today=today,
        start=start,
        end=end,
        rows=rows,
        totals=metrics.summary(rows),
        latest=latest,
    )
    facts.granularity = _granularity(rows, start, end)
    facts.lines = _scope_lines(facts)

    if rows.empty:
        facts.lines.append("No article matches this request.")
        if latest is not None:
            facts.lines.append(f"Most recent article in the archive: {_day(latest)}.")
        return facts

    totals = facts.totals
    facts.lines += [
        f"Articles: {totals['articles']} (bullish {totals['bullish']}, neutral {totals['neutral']}, "
        f"bearish {totals['bearish']}).",
        f"Net sentiment: {_signed(totals['net_sentiment'])}, on a scale from -2 (all strongly "
        "bearish) to +2 (all strongly bullish).",
        f"Claims or forecasts: {round(totals['claims_share'] * 100)}% of the articles; "
        "the rest are reported facts.",
    ]
    facts.lines += _topic_lines(facts)
    facts.sources, facts.source_lines = _sources(rows, intent.topic)
    return facts


def _scope_lines(facts: Facts) -> list[str]:
    intent = facts.intent
    if facts.start is None:
        dates = facts.rows["published_at"].dropna()
        period = (
            f"whole archive, articles from {_day(dates.min().date())} to {_day(dates.max().date())}"
            if len(dates)
            else "whole archive"
        )
    elif facts.start == facts.end:
        period = _day(facts.start)
    else:
        period = f"{_day(facts.start)} to {_day(facts.end)}"

    lines = [f"Today: {_day(facts.today)}.", f"Period: {period}."]
    lines.append(
        "Commodities: "
        + (", ".join(commodity_label(c) for c in intent.commodities) if intent.commodities else "all")
        + "."
    )
    if intent.direction != "ANY":
        lines.append(f"Only {direction_label(intent.direction).lower()} articles.")
    if intent.event_types:
        lines.append("Event types: " + ", ".join(event_label(e) for e in intent.event_types) + ".")
    if intent.keywords:
        lines.append("Articles mentioning: " + ", ".join(intent.keywords) + ".")
    return lines


def _topic_lines(facts: Facts) -> list[str]:
    rows, topic = facts.rows, facts.intent.topic
    lines = []

    if topic in {"SUMMARY", "COMPARE_COMMODITIES"} and rows["commodity"].nunique() > 1:
        by_commodity = metrics.net_sentiment(rows, "commodity")
        order = "net_sentiment" if topic == "COMPARE_COMMODITIES" else "articles"
        by_commodity = by_commodity.sort_values(order, ascending=False)
        if topic == "SUMMARY":
            by_commodity = by_commodity.head(5)
        lines.append("By commodity:")
        lines += [
            f"- {commodity_label(r.commodity)}: net sentiment {_signed(r.net_sentiment)}, "
            f"{r.articles} articles ({r.bullish} bullish, {r.neutral} neutral, {r.bearish} bearish)"
            for r in by_commodity.itertuples(index=False)
        ]

    if topic == "SENTIMENT_TREND":
        series = metrics.net_sentiment_over_time(rows, facts.granularity).tail(MAX_PERIODS)
        unit = "day" if facts.granularity == "day" else "week (weeks start on Monday)"
        lines.append(f"Net sentiment per {unit}:")
        lines += [
            f"- {_day(r.period.date())}: net sentiment {_signed(r.net_sentiment)}, {r.articles} articles"
            for r in series.itertuples(index=False)
        ]

    if topic == "EVENTS":
        counts = metrics.event_counts(rows)
        table = counts.pivot_table(
            index="event_type", columns="direction", values="articles", aggfunc="sum", fill_value=0
        )
        table["total"] = table.sum(axis=1)
        lines.append("By event type:")
        for event, row in table.sort_values("total", ascending=False).iterrows():
            lines.append(
                f"- {event_label(event)}: {int(row['total'])} articles "
                f"({int(row.get('BULLISH', 0))} bullish, {int(row.get('NEUTRAL', 0))} neutral, "
                f"{int(row.get('BEARISH', 0))} bearish)"
            )

    return lines


def _sources(rows: pd.DataFrame, topic: str) -> tuple[list[Source], list[str]]:
    """Most recent first for article lists, otherwise the strongest signals first."""
    ranked = rows.assign(strength=metrics.signed_score(rows).abs())
    if topic == "ARTICLES":
        ranked = ranked.sort_values("published_at", ascending=False, na_position="last")
        limit = MAX_ARTICLE_SOURCES
    else:
        ranked = ranked.sort_values(
            ["strength", "published_at"], ascending=[False, False], na_position="last"
        )
        limit = MAX_SOURCES

    sources, lines = [], []
    for number, row in enumerate(ranked.head(limit).itertuples(index=False), start=1):
        published = row.published_at if pd.notna(row.published_at) else None
        sources.append(
            Source(
                number=number,
                published=published,
                source=row.source,
                title=row.title,
                url=row.url,
                commodity=row.commodity,
                direction=row.direction,
                intensity=int(row.intensity) if pd.notna(row.intensity) else 0,
            )
        )
        reason = " ".join(str(row.reason).split())
        if len(reason) > MAX_REASON_CHARS:
            reason = reason[: MAX_REASON_CHARS - 3] + "..."
        when = _day(published.date()) if published is not None else "date unknown"
        lines.append(
            f"[{number}] {when}, {row.source}: \"{row.title}\". "
            f"{commodity_label(row.commodity)}, {direction_label(row.direction).lower()}"
            f" (intensity {sources[-1].intensity}). Model's reason: {reason}"
        )
    return sources, lines


def _dataset_facts(frame: pd.DataFrame, intent: Intent, today: date, latest) -> Facts:
    status = metrics.verification_status(frame)
    cost = metrics.annotation_cost(frame)
    facts = Facts(
        intent=intent,
        today=today,
        start=None,
        end=None,
        rows=frame.iloc[0:0],
        totals=metrics.summary(frame.iloc[0:0]),
        latest=latest,
    )
    model = frame["model_name"].iloc[0] if len(frame) else "unknown"
    schema = frame["schema_version"].iloc[0] if len(frame) else "unknown"
    facts.lines = [
        f"Today: {_day(today)}.",
        f"Annotation run: model {model}, schema {schema}.",
        f"Articles annotated by the model: {status['annotated']}.",
        f"Articles checked by hand: {status['verified']}, of which {status['blind']} blind "
        f"and {status['ambiguous']} marked ambiguous. The target is 50 blind labels.",
    ]
    if cost["articles"]:
        facts.lines.append(
            f"Annotation time on CPU: median {cost['median_seconds']:.1f} seconds per article, "
            f"{round(cost['total_minutes'])} minutes in total."
        )
    agreement = metrics.agreement(frame, blind_only=True)
    if agreement.empty:
        facts.lines.append("No blind hand labels yet, so the model's accuracy is not measured yet.")
    else:
        facts.lines.append("Agreement between model and blind hand labels:")
        facts.lines += [
            f"- {r.field}: {round(r.agreement * 100)}% ({r.agreeing} of {r.compared})"
            for r in agreement.itertuples(index=False)
        ]
    return facts


def _granularity(rows: pd.DataFrame, start, end) -> str:
    if start is not None and end is not None:
        span = (end - start).days
    else:
        dates = rows["published_at"].dropna()
        span = (dates.max() - dates.min()).days if len(dates) else 0
    return "day" if span <= 31 else "week"


def _day(value: date) -> str:
    return f"{value.day} {value:%b %Y}"


def _signed(value) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:+.2f}"
