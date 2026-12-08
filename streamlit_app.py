"""Energy News Intelligence: dashboard of the annotated energy news.

Run from the project folder:

    streamlit run streamlit_app.py

This file only lays out the page. Data loading is in dashboard/data.py,
every number is computed in dashboard/metrics.py, the charts are built in
dashboard/charts.py and the Ask tab is in dashboard/chat_tab.py (its logic
lives in the assistant package).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import charts, chat_tab, data, label_tab, metrics
from dashboard.labels import certainty_label, commodity_label, direction_label, event_label


BLIND_TARGET = 50  # first 50 articles labelled blind, see docs/labelling_guidelines.md

st.set_page_config(
    page_title="Energy News Intelligence",
    page_icon=":material/bolt:",
    layout="wide",
)


@st.cache_data(ttl=300, show_spinner="Loading annotations...")
def load() -> data.LoadedData:
    return data.load_annotations()


def show(chart) -> None:
    """Pass the chart's own height to Streamlit, which otherwise shrinks
    horizontal bar charts placed in columns."""
    height = chart.height if isinstance(chart.height, int) else "content"
    st.altair_chart(chart, width="stretch", height=height)


def signed(value) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:+.2f}"


def percent(value) -> str:
    return f"{value:.0%}"


# Header and data ----------------------------------------------------------

st.title("Energy News Intelligence")
st.caption(
    "Energy market news from four public RSS feeds, annotated by a local LLM running on "
    "Ollama. Every label is model output; the Label and Evaluation tabs measure it against hand labels."
)

try:
    loaded = load()
except data.DataUnavailable as error:
    st.error(str(error), icon=":material/error:")
    st.stop()

if loaded.warning:
    st.warning(loaded.warning, icon=":material/warning:")

runs = metrics.annotation_runs(loaded.frame)
if runs.empty:
    st.info("No annotations yet. Run `python run_pipeline.py` first.", icon=":material/info:")
    st.stop()

with st.sidebar:
    st.header("Data")
    run_index = st.selectbox(
        "Annotation run",
        options=list(range(len(runs))),
        format_func=lambda i: (
            f"{runs.at[i, 'model_name']} · {runs.at[i, 'schema_version']} "
            f"({runs.at[i, 'articles']})"
        ),
        help=(
            "Model, schema version and number of articles. Each combination is stored "
            "separately, so runs can be compared."
        ),
    )
    st.caption(f"Source: {loaded.source}")
    if st.button("Reload data", icon=":material/refresh:"):
        load.clear()
        st.rerun()

model_name = runs.at[run_index, "model_name"]
schema_version = runs.at[run_index, "schema_version"]
run_frame = metrics.select_run(loaded.frame, model_name, schema_version)

# Filters ------------------------------------------------------------------

dates = run_frame["published_at"].dropna()
first_day = dates.min().date() if len(dates) else None
last_day = dates.max().date() if len(dates) else None

filter_columns = st.columns([1.8, 1.4, 1.4, 1, 1.4], vertical_alignment="bottom")

include_not_relevant = filter_columns[4].toggle(
    "Show not relevant",
    value=False,
    help="Articles the model marked as not about an energy commodity market.",
)

if first_day is not None:
    period = filter_columns[0].date_input(
        "Published (UTC)",
        value=(first_day, last_day),
        min_value=first_day,
        max_value=last_day,
    )
else:
    period = ()
start_day = period[0] if len(period) > 0 else None
end_day = period[1] if len(period) > 1 else start_day
if (start_day, end_day) == (first_day, last_day):
    start_day = end_day = None  # full range: keep articles without a date too

commodity_options = run_frame["commodity"].value_counts().index.tolist()
if not include_not_relevant:
    commodity_options = [code for code in commodity_options if code != "NOT_RELEVANT"]
selected_commodities = filter_columns[1].multiselect(
    "Commodity",
    options=commodity_options,
    format_func=commodity_label,
    placeholder="All commodities",
)

source_options = run_frame["source"].value_counts().index.tolist()
selected_sources = filter_columns[2].multiselect(
    "Source",
    options=source_options,
    placeholder="All sources",
)

span_days = (last_day - first_day).days if first_day is not None else 0
granularity = filter_columns[3].segmented_control(
    "Group by",
    options=["day", "week"],
    default="day" if span_days <= 45 else "week",
    format_func=str.capitalize,
    required=True,
)

filtered = metrics.apply_filters(
    run_frame,
    start=start_day,
    end=end_day,
    commodities=selected_commodities,
    sources=selected_sources,
    include_not_relevant=include_not_relevant,
)

overview_tab, ask_tab, articles_tab, label_tab_area, dataset_tab = st.tabs(
    ["Overview", "Ask", "Articles", "Label", "Evaluation"]
)

# Overview -----------------------------------------------------------------

with overview_tab:
    if filtered.empty:
        st.info("No articles match these filters.", icon=":material/filter_alt_off:")
    else:
        totals = metrics.summary(filtered)
        kpis = st.columns(5)
        kpis[0].metric("Articles", totals["articles"], border=True)
        kpis[1].metric("Bullish", totals["bullish"], border=True)
        kpis[2].metric("Neutral", totals["neutral"], border=True)
        kpis[3].metric("Bearish", totals["bearish"], border=True)
        kpis[4].metric(
            "Net sentiment",
            signed(totals["net_sentiment"]),
            border=True,
            help=(
                "Mean over the articles of +intensity for bullish, -intensity for bearish "
                "and 0 for neutral. From -2 (all strongly bearish) to +2 (all strongly bullish)."
            ),
        )

        st.markdown(f"**Articles per {granularity}, by expected price direction**")
        show(charts.articles_over_time(metrics.articles_by_period(filtered, granularity), granularity))

        left, right = st.columns(2, gap="large")
        with left:
            st.markdown("**Net sentiment by commodity**")
            show(charts.net_sentiment_by_commodity(metrics.net_sentiment(filtered, "commodity")))
        with right:
            st.markdown("**Event types**")
            show(charts.event_types(metrics.event_counts(filtered)))

        st.markdown(f"**Net sentiment per {granularity}**")
        trend_options = ["ALL"] + filtered["commodity"].value_counts().index.tolist()
        trend_commodity = st.selectbox(
            "Commodity",
            options=trend_options,
            format_func=lambda code: "All commodities" if code == "ALL" else commodity_label(code),
            key="trend_commodity",
        )
        trend_frame = (
            filtered if trend_commodity == "ALL" else filtered[filtered["commodity"] == trend_commodity]
        )
        show(
            charts.net_sentiment_over_time(
                metrics.net_sentiment_over_time(trend_frame, granularity), granularity
            )
        )
        st.caption(
            f"Dates in UTC. Claims and forecasts are {percent(totals['claims_share'])} of these "
            "articles. Directions are the model's reading of each headline and summary, not "
            "observed price moves."
        )

# Ask ----------------------------------------------------------------------

with ask_tab:
    chat_tab.render(run_frame, run_key=f"{model_name}::{schema_version}")

# Articles -----------------------------------------------------------------

with articles_tab:
    query = st.text_input("Search titles", placeholder="e.g. Hormuz")
    table = filtered
    if query:
        table = table[table["title"].str.contains(query, case=False, regex=False)]
    table = table.sort_values("published_at", ascending=False, na_position="last")

    view = pd.DataFrame(
        {
            "Published": table["published_at"],
            "Source": table["source"],
            "Title": table["title"],
            "Link": table["url"].replace("", None),
            "Commodity": table["commodity"].map(commodity_label),
            "Direction": table["direction"].map(direction_label),
            "Intensity": table["intensity"],
            "Event": table["event_type"].map(event_label),
            "Certainty": table["certainty"].map(certainty_label),
            "Countries": table["countries"],
        }
    )
    if view["Link"].isna().all():
        view = view.drop(columns="Link")

    st.caption(f"{len(table)} articles. Select a row to read the model's reasoning.")
    selection = st.dataframe(
        view,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key="articles_table",
        column_config={
            "Published": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm"),
            "Title": st.column_config.TextColumn(width="large"),
            "Link": st.column_config.LinkColumn(display_text="Open"),
            "Intensity": st.column_config.NumberColumn(format="%d"),
        },
    )

    selected_rows = selection.selection.rows
    if selected_rows:
        article = table.iloc[selected_rows[0]]
        with st.container(border=True):
            st.markdown(f"#### {article['title']}")
            published = (
                article["published_at"].strftime("%d %b %Y %H:%M UTC")
                if pd.notna(article["published_at"])
                else "date unknown"
            )
            st.caption(f"{article['source']} · {published}")
            if article["url"]:
                st.markdown(f"[Read the article]({article['url']})")
            details = st.columns(2, gap="large")
            with details[0]:
                st.markdown("**Feed summary**")
                st.write(article["summary"] or "No summary in the feed.")
            with details[1]:
                st.markdown("**Model reading**")
                other = ", ".join(
                    commodity_label(code) for code in article["other_commodities"].split(",") if code
                )
                st.markdown(
                    f"{direction_label(article['direction'])}, intensity {article['intensity']} · "
                    f"{commodity_label(article['commodity'])}"
                    + (f" (also {other})" if other else "")
                    + f" · {event_label(article['event_type'])} · "
                    f"{certainty_label(article['certainty'])}"
                )
                st.write(article["reason"])
                if article["effect"]:
                    st.caption(
                        f"Mechanism: {article['effect'].replace('_', ' ').lower()}, "
                        f"{article['horizon'].replace('_', ' ').lower()}"
                    )
                if article["summary_it"]:
                    st.caption(f"Riassunto: {article['summary_it']}")

    st.download_button(
        "Download these articles (CSV)",
        data=table.to_csv(index=False).encode("utf-8-sig"),
        file_name="articles.csv",
        mime="text/csv",
        icon=":material/download:",
    )

# Label --------------------------------------------------------------------

with label_tab_area:
    label_tab.render(run_frame, on_saved=load.clear)

# Evaluation ---------------------------------------------------------------

with dataset_tab:
    status = metrics.verification_status(run_frame)
    counters = st.columns(4)
    counters[0].metric("Annotated by the model", status["annotated"], border=True)
    counters[1].metric("Checked by hand", status["verified"], border=True)
    counters[2].metric("Of which blind", status["blind"], border=True)
    counters[3].metric("Ambiguous", status["ambiguous"], border=True)

    st.progress(
        min(status["blind"] / BLIND_TARGET, 1.0),
        text=f"Blind labels: {status['blind']} of {BLIND_TARGET}",
    )
    st.caption(
        "Counts cover the whole annotation run, whatever the filters above. The rules for "
        "hand labels are in docs/labelling_guidelines.md."
    )

    if status["verified"] == 0:
        st.info(
            "No hand labels yet. Label articles in the Label tab: this tab then shows how "
            "often each model run agrees with them.",
            icon=":material/fact_check:",
        )
    else:
        comparison = metrics.compare_runs(loaded.frame)
        if not comparison.empty:
            st.markdown("**Model runs compared on the same blind labels**")
            st.caption(
                "Ambiguous articles left out. The interval is a 95% Wilson interval: with "
                "few labels it is wide, and two runs whose intervals overlap are not "
                "clearly different."
            )
            view = pd.DataFrame(
                {
                    "Run": comparison["model_name"] + " · " + comparison["schema_version"],
                    "Articles": comparison["articles"],
                    "Direction accuracy": comparison["direction_accuracy"],
                    "95% interval": [
                        f"{low:.0%} to {high:.0%}"
                        for low, high in zip(comparison["direction_low"], comparison["direction_high"])
                    ],
                    "Direction macro-F1": comparison["direction_macro_f1"],
                    "Commodity": comparison["commodity_accuracy"],
                    "Intensity": comparison["intensity_accuracy"],
                    "Event type": comparison["event_type_accuracy"],
                    "Certainty": comparison["certainty_accuracy"],
                }
            )
            for column in ["Direction accuracy", "Commodity", "Intensity", "Event type", "Certainty"]:
                view[column] = view[column].map(lambda v: "n/a" if pd.isna(v) else f"{v:.0%}")
            view["Direction macro-F1"] = view["Direction macro-F1"].map(lambda v: f"{v:.2f}")
            st.dataframe(view, hide_index=True)
            st.markdown(f"**Selected run: {model_name} · {schema_version}**")
        agreement_columns = {
            "field": "Field",
            "compared": "Articles",
            "agreeing": "Model agrees",
            "agreement": "Agreement",
        }
        agreement_config = {
            "Agreement": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1)
        }
        blind_part, all_part = st.columns(2, gap="large")
        with blind_part:
            st.markdown("**Agreement on blind labels**")
            st.caption("The honest measure: labelled without seeing the model's answer.")
            blind_agreement = metrics.agreement(run_frame, blind_only=True)
            if blind_agreement.empty:
                st.write("No blind labels yet.")
            else:
                st.dataframe(
                    blind_agreement.rename(columns=agreement_columns),
                    hide_index=True,
                    column_config=agreement_config,
                )
        with all_part:
            st.markdown("**Agreement on all hand labels**")
            st.caption("Includes labels set with the model's answer in view.")
            st.dataframe(
                metrics.agreement(run_frame).rename(columns=agreement_columns),
                hide_index=True,
                column_config=agreement_config,
            )

        st.markdown("**Direction: hand label (rows) against model label (columns)**")
        confusion = metrics.direction_confusion(run_frame)
        confusion.index = [direction_label(code) for code in confusion.index]
        confusion.columns = [direction_label(code) for code in confusion.columns]
        st.dataframe(confusion)

    cost = metrics.annotation_cost(run_frame)
    if cost["articles"]:
        st.caption(
            f"Annotation cost on CPU: median {cost['median_seconds']:.1f} s per article, "
            f"{cost['total_minutes']:.0f} minutes for {cost['articles']} articles."
        )
