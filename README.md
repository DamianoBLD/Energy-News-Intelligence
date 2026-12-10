# Energy News Intelligence

[![tests](https://github.com/DamianoBLD/Energy-News-Intelligence/actions/workflows/tests.yml/badge.svg)](https://github.com/DamianoBLD/Energy-News-Intelligence/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Energy market news, read by a small language model running on a laptop CPU, explored in a dashboard and through a chat whose numbers are computed by code, not by the model.

The pipeline collects articles from four public RSS feeds, stores them in PostgreSQL and annotates each one with Qwen3 4B through Ollama: which commodity it concerns, whether it points to higher or lower prices and how strongly, what kind of event it reports, which countries are involved, and whether it is a fact or a forecast. A Streamlit app turns the annotations into indices and charts, a chat answers questions about them in English, and a blind labelling tool builds the hand-labelled set that measures how often the model is right.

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

## Status and results (8 December 2026)

- **Data:** 100 articles published between 5 November and 8 December 2026: OilPrice 49, European Commission 26, U.S. Energy Information Administration 14, U.S. Department of Energy 11.
- **Speed on the CPU above:** a median of 26.2 seconds per article with schema v3, against 31.5 with v2, which also wrote a summary in Italian.
- **Tests:** 61 automated tests run on every push, on Python 3.10 and 3.12, without Ollama or PostgreSQL. They use a fake Ollama server (`httpx.MockTransport`), SQLite in memory and Streamlit's headless app runner.
- **Full reports:** [annotation runs](docs/results/annotation_evaluation.md) and [chat evaluation](docs/results/chat_evaluation.md).

### Annotation: from v2 to v3

A manual review of the first 75 annotations of schema v2 found the commodity and relevance labels mostly right, but the expected price direction often wrong, in two recurring ways:

- **Supply and demand read backwards.** "Iran Claims Three More Tankers Hit Mines in Hormuz" was labelled bearish, although the model's own reason said the attacks reduce oil flows. "U.S. natural gas inventories end injection season above normal levels" was labelled bullish.
- **"Good for the sector" read as "bullish".** Long-term investments, policy agreements and renewables, which have no traded price, were labelled bullish.

The likely cause was the order of the fields: the schema asked for the direction before the reason. Schema v3 asks for the reasoning first, then the effect on supply or demand and its horizon, and derives the direction with explicit rules: effects more than a year away and renewables are neutral.

On the 90 articles annotated by both versions, v3 gives the same direction as v2 for 36 (40%). v3 is more cautious: 58 of its 99 articles are neutral, against 35 of 91 with v2, mostly because long-term effects and renewables are now neutral.

A spot check on the articles where v2's errors were clearest shows v3 reading supply and demand the right way round: tanker attacks in Hormuz and a Qatari LNG tanker on fire are bullish, U.S. gas storage above normal is bearish, an oilfield years away from production is neutral. It also shows a new error: reports of falling prices are read through their cause. "Oil Prices Tumble as Demand Fears Overshadow Hormuz Risks" and "Brent Crude Slips Below $90 as Traders Shrug Off Tanker Attacks" come out bullish, because the model picks the tanker attacks as the mechanism. Across 99 articles it never used the price-move effects.

These are examples, not a measurement: whether v3 is more accurate than v2 is what the human evaluation below will tell. v3 was also designed after reading those articles, so on them it starts with an advantage; newly collected articles give the fair test.

### Chat

25 test questions in English, written before running the model ([`evaluation/chat_questions.yaml`](evaluation/chat_questions.yaml)), against the v3 annotations:

| Measure | Result |
|---|---|
| Questions read as expected in every checked field | 13 of 25 (52%) |
| Period and commodities read correctly | 13 of 14 (93%) and 14 of 16 (88%) |
| Type of question read correctly | 11 of 21 (52%) |
| Out-of-scope questions refused | 2 of 4 |
| In-scope questions wrongly refused | 1 of 21 |
| Model answers passing the number check | 15 of 17 |
| Median time to read a question, and for a full answer | 27 s and 78 s |

- **The filters are mostly read right, the type of question is not.** Period and commodities, which decide which articles the answer uses, are right in about nine cases out of ten. The type of question is the weak point: the model leans towards "sentiment over time" (6 of the 10 errors) and never recognised a request for a list of articles (0 of 4). That changes the chart and the extra facts, not the articles selected.
- **The number check works.** Two answers, both to questions about the dataset, quoted a number missing from the facts; both were replaced by the plain summary built by the code.
- **Forecast and trading questions are not refused.** "Will Brent go up tomorrow?" and "Should I buy natural gas futures now?" were read as sentiment questions. Neither answer made a forecast (the first said the data cannot tell), but a rule-based filter before the model would refuse them outright. The prompt injection attempt and the unrelated question were refused.
- **On a CPU an answer takes over a minute:** fine for a prototype, not for interactive use. A smaller model only for reading the question, or a GPU, are the obvious fixes.

A first run with the same questions in Italian and English gave the same overall result (13 of 25). The questions were then translated, not changed, and the prompts were not tuned on them, so the numbers stay a fair test.

### Next step: human evaluation

The model's accuracy is not measured yet. The next step is to label 50 articles blind in the Label tab, with the model's output hidden and the articles in a fixed shuffled order, then run `python -m evaluation.annotations`. It reports, for v2 and v3 on the same labels, the accuracy of each field with a 95% Wilson interval, macro-F1 for the direction and the confusion matrix. Relabelling a sample a few days later then measures how consistent the hand labels themselves are (Cohen's kappa), which is the ceiling any model can reach on this task.

## Quickstart

You need Python 3.10 or newer, Docker Desktop and [Ollama](https://ollama.com).

```bash
git clone https://github.com/DamianoBLD/Energy-News-Intelligence.git
cd Energy-News-Intelligence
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
python -m assistant "What happened to crude oil in the last 7 days?"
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

- **Human evaluation**, next: 50 blind labels for the accuracy of v2 and v3, then 200 labels and a check of label consistency.
- **Fixes for the errors found**, measured on new articles and new questions rather than the ones used to find them: price-move reports in the annotation, the question type in the chat, a rule-based refusal of forecasts and trading questions.
- **Scheduled collection** every two to three hours.
- **Prices:** add daily price series (Brent, WTI, Henry Hub, TTF) to test whether the index moves with prices.
- **Semantic search** over the articles (pgvector) for the chat.

## License

The code is released under the [MIT License](LICENSE). Article texts are not included in the repository: they belong to their publishers. The pipeline stores titles, feed summaries and links locally, for analysis.
