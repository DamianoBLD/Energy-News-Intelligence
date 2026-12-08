"""One question, start to finish: read it, compute the facts, write, check.

    plan()     the model reads the question; the code computes the facts
    stream()   the model writes the answer from the facts (or a fixed text)
    finish()   every number in the answer is checked against the facts

ask() chains the three for the command line and the tests; the Streamlit
page calls them one by one to show the answer while it is being written.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from typing import Iterator

import pandas as pd

from assistant import llm
from assistant.check import unsupported_numbers
from assistant.facts import Facts, build_facts
from dashboard import charts, metrics
from dashboard.labels import commodity_label

COMMODITIES_IT = {
    "CRUDE_OIL": "petrolio greggio",
    "REFINED_PRODUCTS": "prodotti raffinati",
    "NATURAL_GAS": "gas naturale",
    "LNG": "GNL",
    "ELECTRICITY": "elettricità",
    "COAL": "carbone",
    "NUCLEAR": "nucleare",
    "RENEWABLES": "rinnovabili",
}
MONTHS_IT = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]


@dataclass
class Plan:
    question: str
    intent: llm.Intent
    intent_understood: bool
    facts: Facts
    seconds: float


@dataclass
class Reply:
    plan: Plan
    text: str
    generated: bool  # written by the model (True) or a fixed text (False)
    replaced: bool = False  # the model's text failed the number check
    unsupported: list[str] = field(default_factory=list)
    seconds: float = 0.0


def plan(question: str, frame: pd.DataFrame, today: date, previous_question=None, client=None) -> Plan:
    started = time.perf_counter()
    intent, understood = llm.read_question(question, today, previous_question, client=client)
    facts = build_facts(frame, intent, today)
    return Plan(question, intent, understood, facts, time.perf_counter() - started)


def needs_model(plan: Plan) -> bool:
    """Out-of-scope questions and empty results get a fixed text, without the model."""
    if plan.intent.topic == "OUT_OF_SCOPE":
        return False
    if plan.intent.topic == "DATASET":
        return True
    return plan.facts.articles > 0


def stream(plan: Plan, client=None) -> Iterator[str]:
    if not needs_model(plan):
        yield fixed_text(plan)
        return
    yield from llm.stream_answer(
        plan.question, plan.facts.text(), plan.intent.language, client=client
    )


def finish(plan: Plan, text: str, seconds: float = 0.0) -> Reply:
    if not needs_model(plan):
        return Reply(plan, text, generated=False, seconds=seconds)
    unsupported = unsupported_numbers(text, plan.facts.text(), plan.question)
    if unsupported or not text.strip():
        return Reply(
            plan,
            fixed_text(plan),
            generated=False,
            replaced=True,
            unsupported=unsupported,
            seconds=seconds,
        )
    return Reply(plan, text.strip(), generated=True, seconds=seconds)


def ask(question: str, frame: pd.DataFrame, today: date, previous_question=None, client=None) -> Reply:
    prepared = plan(question, frame, today, previous_question, client=client)
    started = time.perf_counter()
    text = "".join(stream(prepared, client=client))
    return finish(prepared, text, prepared.seconds + time.perf_counter() - started)


def build_chart(facts: Facts):
    """The chart that goes with the answer, from the same rows as the facts."""
    rows, granularity = facts.rows, facts.granularity
    kind = facts.chart
    if kind == "volume":
        return charts.articles_over_time(metrics.articles_by_period(rows, granularity), granularity)
    if kind == "trend":
        return charts.net_sentiment_over_time(
            metrics.net_sentiment_over_time(rows, granularity), granularity
        )
    if kind == "commodities":
        return charts.net_sentiment_by_commodity(metrics.net_sentiment(rows, "commodity"))
    if kind == "events":
        return charts.event_types(metrics.event_counts(rows))
    return None


def fixed_text(plan: Plan) -> str:
    """Answer built only from the facts, in the question's language."""
    italian = plan.intent.language == "it"
    facts = plan.facts

    if plan.intent.topic == "OUT_OF_SCOPE":
        if italian:
            return (
                "Posso rispondere solo su quello che contengono le notizie raccolte: quali "
                "commodity, quale direzione di prezzo legge il modello, quali eventi, quali "
                "articoli. Non faccio previsioni di prezzo e non do consigli di trading."
            )
        return (
            "I can only answer about what the collected news contains: which commodities, the "
            "price direction the model reads, which events, which articles. I do not forecast "
            "prices or give trading advice."
        )

    if plan.intent.topic == "DATASET":
        return " ".join(line for line in facts.lines[1:] if not line.startswith("- "))

    scope = _scope_it(plan) if italian else _scope_en(plan)
    if facts.articles == 0:
        if italian:
            latest = f" L'articolo più recente in archivio è del {_day_it(facts.latest)}." if facts.latest else ""
            return f"Non ci sono articoli per questa richiesta ({scope}).{latest}"
        latest = f" The most recent article in the archive is from {_day_en(facts.latest)}." if facts.latest else ""
        return f"No article matches this request ({scope}).{latest}"

    t = facts.totals
    net = f"{t['net_sentiment']:+.2f}"
    top = "; ".join(f"[{s.number}] {s.title}" for s in facts.sources[:3])
    if italian:
        return (
            f"{scope[0].upper() + scope[1:]}: {t['articles']} articoli, {t['bullish']} rialzisti, "
            f"{t['neutral']} neutrali e {t['bearish']} ribassisti, con un sentiment netto di {net} "
            f"(da -2 a +2). Notizie in evidenza: {top}."
        )
    return (
        f"{scope[0].upper() + scope[1:]}: {t['articles']} articles, {t['bullish']} bullish, "
        f"{t['neutral']} neutral and {t['bearish']} bearish, with a net sentiment of {net} "
        f"(from -2 to +2). Top stories: {top}."
    )


def _scope_it(plan: Plan) -> str:
    facts, intent = plan.facts, plan.intent
    if facts.start is None:
        period = "in tutto l'archivio"
    elif facts.start == facts.end:
        period = f"il {_day_it(facts.start)}"
    else:
        period = f"dal {_day_it(facts.start)} al {_day_it(facts.end)}"
    what = ", ".join(COMMODITIES_IT.get(c, c) for c in intent.commodities) or "tutte le commodity"
    extra = f", articoli che citano {', '.join(intent.keywords)}" if intent.keywords else ""
    return f"{what} {period}{extra}"


def _scope_en(plan: Plan) -> str:
    facts, intent = plan.facts, plan.intent
    if facts.start is None:
        period = "across the whole archive"
    elif facts.start == facts.end:
        period = f"on {_day_en(facts.start)}"
    else:
        period = f"from {_day_en(facts.start)} to {_day_en(facts.end)}"
    what = ", ".join(commodity_label(c).lower() for c in intent.commodities) or "all commodities"
    extra = f", articles mentioning {', '.join(intent.keywords)}" if intent.keywords else ""
    return f"{what} {period}{extra}"


def _day_it(value: date) -> str:
    return f"{value.day} {MONTHS_IT[value.month - 1]} {value.year}"


def _day_en(value: date) -> str:
    return f"{value.day} {value:%b %Y}"
