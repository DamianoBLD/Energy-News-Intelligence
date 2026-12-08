"""The Ask tab: questions in plain language over one annotation run.

Only layout. The work is done by the assistant package: the local model
reads the question and writes the answer, the code computes every number and
checks the answer before it stays on screen.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import streamlit as st

from assistant import core, llm
from dashboard.labels import commodity_label, direction_label, event_label

EXAMPLES = [
    "Cosa è successo al petrolio negli ultimi 7 giorni?",
    "Quali commodity sono più ribassiste questa settimana?",
    "Quali notizie parlano di Hormuz?",
    "Which kinds of events dominate this month?",
]

TOPICS = {
    "SUMMARY": "summary",
    "SENTIMENT_TREND": "sentiment over time",
    "COMPARE_COMMODITIES": "commodity comparison",
    "EVENTS": "event types",
    "ARTICLES": "list of articles",
    "DATASET": "labelled dataset",
    "OUT_OF_SCOPE": "outside what the data covers",
}

PERIODS = {
    "TODAY": "today",
    "YESTERDAY": "yesterday",
    "LAST_7_DAYS": "last 7 days",
    "LAST_30_DAYS": "last 30 days",
    "ALL": "whole archive",
}


def render(frame, run_key: str) -> None:
    history = st.session_state.setdefault(f"chat::{run_key}", [])

    st.caption(
        f"Ask in Italian or English. {llm.CHAT_MODEL} on Ollama reads the question, the code "
        "selects the articles and computes every number, then the model writes the answer. An "
        "answer quoting a number that is not in the data is replaced by a plain summary. "
        "The filters above do not apply here. On a CPU an answer can take a minute."
    )

    picked = None
    example_columns = st.columns(len(EXAMPLES))
    for column, example in zip(example_columns, EXAMPLES):
        if column.button(example, key=f"example::{example}", width="stretch", help=example):
            picked = example

    if history and st.button("Clear the conversation", icon=":material/delete:", type="tertiary"):
        history.clear()
        st.rerun()

    messages = st.container()
    with messages:
        for entry in history:
            _show_entry(entry)

    typed = st.chat_input("Ask about the news", key="chat_input")
    question = (typed or picked or "").strip()
    if question:
        with messages:
            _answer(question, frame, history)


def _answer(question: str, frame, history: list) -> None:
    with st.chat_message("user"):
        st.markdown(_escape(question))

    previous = next((entry["question"] for entry in reversed(history)), None)
    today = datetime.now(timezone.utc).date()

    with st.chat_message("assistant"):
        try:
            with st.spinner("Reading the question..."):
                plan = core.plan(question, frame, today, previous)
            st.caption(_read_as(plan))
            placeholder = st.empty()
            started = time.perf_counter()
            text = ""
            with st.spinner("Writing the answer..."):
                for piece in core.stream(plan):
                    text += piece
                    placeholder.markdown(_escape(text) + " ▌")
            reply = core.finish(plan, text, plan.seconds + time.perf_counter() - started)
            placeholder.markdown(_escape(reply.text))
            _show_details(reply)
            history.append({"question": question, "reply": reply})
        except llm.OllamaUnavailable as error:
            st.error(str(error), icon=":material/error:")
            history.append({"question": question, "error": str(error)})


def _show_entry(entry: dict) -> None:
    with st.chat_message("user"):
        st.markdown(_escape(entry["question"]))
    with st.chat_message("assistant"):
        if "error" in entry:
            st.error(entry["error"], icon=":material/error:")
            return
        reply = entry["reply"]
        st.caption(_read_as(reply.plan))
        st.markdown(_escape(reply.text))
        _show_details(reply)


def _show_details(reply: core.Reply) -> None:
    plan = reply.plan
    if reply.replaced:
        st.warning(
            "The model's answer quoted numbers that are not in the data "
            f"({', '.join(reply.unsupported) or 'empty answer'}), so this plain summary of the "
            "facts is shown instead.",
            icon=":material/rule:",
        )
    if not plan.intent_understood:
        st.caption("The model's reading of the question could not be used: this is a general summary.")

    chart = core.build_chart(plan.facts)
    if chart is not None:
        height = chart.height if isinstance(chart.height, int) else "content"
        st.altair_chart(chart, width="stretch", height=height)

    if plan.facts.sources:
        with st.expander(f"Sources ({len(plan.facts.sources)})", icon=":material/article:"):
            for source in plan.facts.sources:
                when = source.published.strftime("%d %b %Y") if source.published is not None else ""
                title = f"[{_escape(source.title)}]({source.url})" if source.url else _escape(source.title)
                st.markdown(
                    f"**[{source.number}]** {when} · {_escape(source.source)} · {title}  \n"
                    f"{commodity_label(source.commodity)}, {direction_label(source.direction).lower()}, "
                    f"intensity {source.intensity}"
                )

    with st.expander("How this answer was built", icon=":material/account_tree:"):
        st.markdown("**How the model read the question**")
        st.json(plan.intent.model_dump())
        st.markdown("**Facts computed by the code and given to the model**")
        st.code(plan.facts.text(), language=None, wrap_lines=True)
        origin = (
            "written by the model, every number checked against the facts"
            if reply.generated
            else "fixed text built from the facts"
        )
        st.caption(f"Answer {origin}. {reply.seconds:.0f} s in total.")


def _read_as(plan: core.Plan) -> str:
    intent = plan.intent
    parts = [TOPICS.get(intent.topic, intent.topic)]
    if intent.topic not in {"OUT_OF_SCOPE", "DATASET"}:
        parts.append(PERIODS.get(intent.period, intent.period))
        parts.append(", ".join(commodity_label(c) for c in intent.commodities) or "all commodities")
        if intent.direction != "ANY":
            parts.append(f"only {direction_label(intent.direction).lower()}")
        if intent.event_types:
            parts.append(", ".join(event_label(e) for e in intent.event_types))
        if intent.keywords:
            parts.append("mentioning " + ", ".join(intent.keywords))
        parts.append(f"{plan.facts.articles} articles")
    return "Read as: " + " · ".join(parts)


def _escape(text: str) -> str:
    """Streamlit reads $...$ as LaTeX: "$2.8B loan" must stay a dollar sign."""
    return str(text).replace("$", "\\$")
