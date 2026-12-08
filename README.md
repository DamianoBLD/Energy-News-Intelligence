# Energy News Intelligence

[![tests](https://github.com/DamianoBLD/Commodity/actions/workflows/tests.yml/badge.svg)](https://github.com/DamianoBLD/Commodity/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Energy market news, read by a small language model running on a laptop CPU, explored in a dashboard and through a chat whose numbers are computed by code, not by the model.

The pipeline collects articles from four public RSS feeds, stores them in PostgreSQL and annotates each one with Qwen3 4B through Ollama: which commodity it concerns, whether it points to higher or lower prices and how strongly, what kind of event it reports, which countries are involved, and whether it is a fact or a forecast. A Streamlit app turns the annotations into indices and charts, a chat answers questions about them in Italian or English, and a blind labelling tool builds the hand-labelled set that measures how often the model is right.

![Dashboard overview](docs/images/dashboard.png)

## How it works

```mermaid
flowchart LR
    feeds["4 RSS feeds"] --> collect["Collect<br/>keyword filter, URL dedup"]
    collect --> db[("PostgreSQL")]
    db --> annotate["Annotate<br/>Qwen3 4B on Ollama<br/>JSON schema + Pydantic"]
    annotate --> db
    db --> metrics["Metrics<br/>pandas, no LLM"]
    metrics --> dashboard["Streamlit dashboard"]
    metrics --> chat["Chat"]
```

| Stage | Code | What happens |
|---|---|---|
| Collect | `ingestion/` | Reads the feeds listed in `config/sources.yaml`, keeps energy articles with a whole-word keyword filter, normalises URLs to skip duplicates and stores the rest. |
| Annotate | `processing/` | One call per article to Ollama, constrained by a JSON schema. The model explains what the news does to supply or demand and names that effect and its horizon; the code derives the price direction from them. One row per article, model and schema version; an interrupted run resumes where it stopped. |
| Measure | `dashboard/metrics.py` | Net sentiment, counts by day, commodity and event type, accuracy against hand labels. Plain pandas. |
| Show | `streamlit_app.py`, `dashboard/` | Five tabs: Overview, Ask, Articles, Label (blind hand labelling) and Evaluation. |
| Evaluate | `evaluation/` | Accuracy of every annotation run on the blind labels, and a test set of questions for the chat. Reports in `docs/results/`. |

### How the chat answers

1. The model reads the question and returns a structured request: topic, commodities, period, direction, event types, names to look for. It does not see the data at this step.
2. The code selects the articles and computes the numbers with the same functions as the dashboard.
3. The model writes the answer from those facts only, citing articles as [1], [2].
4. The code checks every number in the answer against the facts. If one is not there, it was calculated or invented, so the answer is replaced by a plain summary built by the code.

Questions about price forecasts, trading or unrelated topics get a fixed reply instead of a generated answer. Under each answer, "How this answer was built" shows the structured request and the facts the model received.

## Design choices

- **Local and CPU-only.** Everything runs on a 16 GB laptop without a GPU (Intel i5-12450H): no API costs, and no data leaves the machine.
- **Structured, validated output.** Constrained decoding with a JSON schema at temperature 0, then Pydantic validation and consistency rules: a neutral article has intensity 0, a not-relevant article is neutral.
- **Mechanism first, direction by rule.** The schema asks for the reasoning before the label, because constrained decoding writes fields in order: a model that names the direction first commits to it before reasoning. In v3 the model names the effect (less supply, more demand...) and the code maps it to bullish, bearish or neutral.
- **Versioned labels.** Each annotation records its model and schema version. A new prompt means a new version, so earlier labels are never overwritten and runs can be compared on the same articles.
- **Text and numbers kept apart.** The model reads and writes text. Every number is computed by code, and the chat's answers are checked against it.
- **Hand labels apart from model output.** Hand labels have their own table, one per article, so every model version is measured against the same labels. The Label tab hides the model's answer by default and records whether each label was given blind, following [the labelling guidelines](docs/labelling_guidelines.md). Accuracy comes with a 95% Wilson interval, because the labelled set is small.
- **Graceful failure.** If PostgreSQL is down, the dashboard reads the last CSV export and says so. If Ollama is down, the chat explains how to start it.

## Status (December 2026)

- **Data:** 91 articles published between 5 November and 8 December 2026: OilPrice 40, European Commission 26, U.S. Energy Information Administration 14, U.S. Department of Energy 11.
- **Speed:** a median of 31.5 seconds per article on the CPU above (schema v2).
- **Tests:** 61 automated tests run on every push, on Python 3.10 and 3.12, without Ollama or PostgreSQL. They use a fake Ollama server (`httpx.MockTransport`), SQLite in memory and Streamlit's headless app runner.
- **Results:** [annotation accuracy](docs/results/annotation_evaluation.md) and [chat evaluation](docs/results/chat_evaluation.md).

### From v2 to v3

A manual review of the first 75 annotations of schema v2 found the commodity and relevance labels mostly right, but the expected price direction often wrong, in two recurring ways:

- **Supply and demand read backwards.** "Iran Claims Three More Tankers Hit Mines in Hormuz" was labelled bearish, although the model's own reason said the attacks reduce oil flows. "U.S. natural gas inventories end injection season above normal levels" was labelled bullish.
- **"Good for the sector" read as "bullish".** Long-term investments, policy agreements and renewables, which have no traded price, were labelled bullish.

The likely cause was the order of the fields: the schema asked for the direction before the reason. Schema v3 asks for the reasoning first, then the effect on supply or demand and its horizon, and derives the direction with explicit rules: effects more than a year away and renewables are neutral. Both versions are stored, so they are compared on the same blind labels. v3 was designed after reading those 75 articles, so its accuracy on them is optimistic; newly collected articles give the fair test.

## Quickstart

You need Python 3.10 or newer, Docker Desktop and [Ollama](https://ollama.com).

```bash
git clone https://github.com/DamianoBLD/Commodity.git
cd Commodity
python -m venv .venv
.venv\Scripts\activate             # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env             # macOS/Linux: cp .env.example .env
                                   # then set a database name, user and password in .env
docker compose up -d               # PostgreSQL 17
ollama pull qwen3:4b-instruct      # about 2.5 GB
python run_pipeline.py             # create tables, collect, annotate, export CSV
streamlit run streamlit_app.py
```

Label articles in the dashboard's Label tab, then measure:

```bash
python -m evaluation.annotations   # accuracy of every run on the blind labels
python -m evaluation.chat          # the chat on the test questions, about half an hour on a CPU
```

Ask a question from the terminal, with the facts and timings printed:

```bash
python -m assistant "Cosa è successo al petrolio negli ultimi 7 giorni?"
```

Run the tests:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

RSS feeds only expose their latest items; OilPrice's covers about half a day. Run `run_pipeline.py` several times a day to avoid gaps.

## Project structure

```
ingestion/        RSS collection, keyword filter, URL normalisation
processing/       LLM annotation (prompt, schema, validation) and CSV export
database/         SQLAlchemy models and connection
dashboard/        data loading, metrics, charts, chat tab
assistant/        chat: reading the question, facts, answer, number check
evaluation/       accuracy of the annotation runs, chat test questions
docs/             labelling guidelines, results
config/           RSS sources
tools/            feed check before activating a new source
tests/            unit and end-to-end tests, no external services needed
run_pipeline.py   pipeline entry point
streamlit_app.py  dashboard entry point
```

## Roadmap

- **More hand labels:** 200 blind labels, so that the difference between runs can be told apart from noise.
- **Scheduled collection** every two to three hours.
- **Prices:** add daily price series (Brent, WTI, Henry Hub, TTF) to test whether the index moves with prices.
- **Semantic search** over the articles (pgvector) for the chat.

## License

The code is released under the [MIT License](LICENSE). Article texts are not included in the repository: they belong to their publishers. The pipeline stores titles, feed summaries and links locally, for analysis.
