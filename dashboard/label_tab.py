"""The Label tab: hand labels for the evaluation set, blind by default.

Articles come in a fixed shuffled order. The model's labels stay hidden
unless asked for, and a label given after seeing them is saved as not blind:
only blind labels measure the model honestly.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard.labels import (
    CERTAINTY_LABELS,
    COMMODITY_LABELS,
    DIRECTIONS,
    EVENT_LABELS,
    certainty_label,
    commodity_label,
    direction_label,
    event_label,
)
from database.queries import articles_for_labelling, save_human_label

BLIND_TARGET = 50
INTENSITY_NAMES = {0: "0 · none", 1: "1 · moderate or local", 2: "2 · strong, can move the benchmark"}


def render(run_frame: pd.DataFrame, on_saved, session_factory=None) -> None:
    try:
        if session_factory is None:
            from database.connection import SessionLocal

            session_factory = SessionLocal
        with session_factory() as session:
            articles = articles_for_labelling(session)
    except Exception as error:  # .env missing or Docker off
        st.info(
            "Labelling saves to PostgreSQL, which is not reachable "
            f"({str(error).splitlines()[0][:120]}). Start Docker Desktop and reload the page.",
            icon=":material/database_off:",
        )
        return

    labelled = [a for a in articles if a["label"] is not None]
    blind = sum(1 for a in labelled if a["label"].blind)
    st.progress(
        min(blind / BLIND_TARGET, 1.0),
        text=f"Blind labels: {blind} of {BLIND_TARGET} · labelled in total: {len(labelled)} of {len(articles)}",
    )
    st.caption(
        "Rules from docs/labelling_guidelines.md: judge the effect on the price of the main "
        "commodity, not the tone of the news; effects more than a year away are neutral; "
        "renewables have no traded price, so they are neutral; not relevant means neutral."
    )

    skipped = st.session_state.setdefault("label_skipped", set())
    queue = [a for a in articles if a["label"] is None and a["article_id"] not in skipped]
    if not queue:
        if skipped and st.button("Show the skipped articles again"):
            skipped.clear()
            st.rerun()
        st.success("No article left to label.", icon=":material/task_alt:")
        _show_recent(labelled)
        return

    article = queue[0]
    show_model = st.toggle(
        "Show the model's labels (this label will then not count as blind)",
        value=False,
        key="label_show_model",
    )

    with st.container(border=True):
        st.markdown(f"#### {_escape(article['title'])}")
        when = article["published_at"].strftime("%d %b %Y %H:%M UTC") if article["published_at"] else ""
        st.caption(f"{article['source']} · {when} · [open the article]({article['url']})")
        st.write(_escape(article["summary"]) or "No summary in the feed.")

    if show_model:
        _show_model_labels(run_frame, article["article_id"])

    with st.form(key=f"label_form_{article['article_id']}", border=False):
        left, right = st.columns(2)
        commodity = left.selectbox(
            "Main commodity",
            options=list(COMMODITY_LABELS),
            index=None,
            format_func=commodity_label,
            placeholder="Choose",
        )
        event_type = right.selectbox(
            "Event type",
            options=list(EVENT_LABELS),
            index=None,
            format_func=event_label,
            placeholder="Choose",
        )
        direction = st.radio(
            "Expected price direction", DIRECTIONS, index=None, horizontal=True,
            format_func=direction_label,
        )
        intensity = st.radio(
            "Intensity", [0, 1, 2], index=None, horizontal=True,
            format_func=INTENSITY_NAMES.get,
        )
        certainty = st.radio(
            "Certainty", list(CERTAINTY_LABELS), index=None, horizontal=True,
            format_func=certainty_label,
        )
        ambiguous = st.checkbox("Ambiguous: I cannot decide either (counted apart)")
        note = st.text_input("Note (optional)")
        submitted = st.form_submit_button("Save and next", type="primary", icon=":material/save:")

    if st.button("Skip this article", icon=":material/skip_next:", type="tertiary"):
        skipped.add(article["article_id"])
        st.rerun()

    if submitted:
        if commodity == "NOT_RELEVANT":
            direction = direction or "NEUTRAL"
        if direction == "NEUTRAL" and intensity is None:
            intensity = 0
        missing = [
            name
            for name, value in [
                ("main commodity", commodity),
                ("event type", event_type),
                ("direction", direction),
                ("intensity", intensity),
                ("certainty", certainty),
            ]
            if value is None
        ]
        if missing:
            st.error("Fill in: " + ", ".join(missing) + ".", icon=":material/error:")
        else:
            try:
                with session_factory() as session:
                    save_human_label(
                        session,
                        article["article_id"],
                        {
                            "commodity": commodity,
                            "direction": direction,
                            "intensity": intensity,
                            "event_type": event_type,
                            "certainty": certainty,
                            "ambiguous": ambiguous,
                            "blind": not show_model,
                            "note": note.strip() or None,
                        },
                    )
            except ValueError as error:
                st.error(str(error), icon=":material/error:")
            else:
                on_saved()
                st.toast("Saved", icon=":material/check:")
                st.rerun()

    _show_recent(labelled)


def _show_model_labels(run_frame: pd.DataFrame, article_id: int) -> None:
    rows = run_frame[run_frame["article_id"] == article_id]
    if rows.empty:
        st.caption("The selected annotation run has no label for this article.")
        return
    row = rows.iloc[0]
    mechanism = f" · {row['effect']}, {row['horizon']}" if row.get("effect") else ""
    st.info(
        f"Model ({row['model_name']} · {row['schema_version']}): "
        f"{commodity_label(row['commodity'])}, {direction_label(row['direction']).lower()} "
        f"{row['intensity']}, {event_label(row['event_type'])}, "
        f"{certainty_label(row['certainty'])}{mechanism}.  \n{_escape(row['reason'])}",
        icon=":material/smart_toy:",
    )


def _show_recent(labelled: list) -> None:
    if not labelled:
        return
    recent = sorted(labelled, key=lambda a: a["label"].labelled_at or pd.Timestamp(0), reverse=True)[:10]
    with st.expander(f"Last labels ({len(labelled)} in total)", icon=":material/history:"):
        st.dataframe(
            pd.DataFrame(
                {
                    "Title": [a["title"] for a in recent],
                    "Commodity": [commodity_label(a["label"].commodity) for a in recent],
                    "Direction": [direction_label(a["label"].direction) for a in recent],
                    "Intensity": [a["label"].intensity for a in recent],
                    "Event": [event_label(a["label"].event_type) for a in recent],
                    "Blind": [a["label"].blind for a in recent],
                    "Ambiguous": [a["label"].ambiguous for a in recent],
                }
            ),
            hide_index=True,
        )


def _escape(text) -> str:
    return str(text or "").replace("$", "\\$")
