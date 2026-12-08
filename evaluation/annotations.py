"""Measure every annotation run against the hand labels.

    python -m evaluation.annotations

Accuracy per field on the blind labels (ambiguous articles left out), with a
95% Wilson interval and macro-F1 for the direction, the direction confusion
matrix of each run, and how the direction changed between the last two
schema versions. Written to docs/results/annotation_evaluation.md.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from dashboard import metrics
from dashboard.labels import DIRECTIONS, direction_label
from evaluation import RESULTS_DIR


def _pct(value) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:.0%}"


def _table(frame: pd.DataFrame) -> list[str]:
    header = "| " + " | ".join(str(c) for c in frame.columns) + " |"
    rule = "|" + "---|" * len(frame.columns)
    rows = ["| " + " | ".join(str(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return [header, rule, *rows]


def _confusion(table: pd.DataFrame, rows_name: str, columns_name: str) -> list[str]:
    shown = table.copy()
    shown.index = [direction_label(code) for code in shown.index]
    shown.columns = [direction_label(code) for code in shown.columns]
    shown.insert(0, f"{rows_name} \\ {columns_name}", shown.index)
    return _table(shown)


def build_report(frame: pd.DataFrame, source: str, generated: str) -> str:
    runs = metrics.annotation_runs(frame)
    articles = frame["article_id"].nunique()
    one_row_per_article = frame.drop_duplicates("article_id")
    status = metrics.verification_status(one_row_per_article)

    lines = [
        "# Annotation evaluation",
        "",
        f"Generated on {generated} from {source}: {articles} articles, {len(runs)} annotation runs, "
        f"{status['verified']} hand-labelled articles ({status['blind']} blind, "
        f"{status['ambiguous']} marked ambiguous).",
        "",
        "## Annotation runs",
        "",
    ]
    run_rows = []
    for run in runs.itertuples(index=False):
        rows = metrics.select_run(frame, run.model_name, run.schema_version)
        cost = metrics.annotation_cost(rows)
        counts = rows["direction"].value_counts()
        run_rows.append(
            {
                "Run": f"{run.model_name} · {run.schema_version}",
                "Articles": run.articles,
                "Median s per article": f"{cost['median_seconds']:.1f}" if cost["median_seconds"] else "n/a",
                "Bullish": int(counts.get("BULLISH", 0)),
                "Neutral": int(counts.get("NEUTRAL", 0)),
                "Bearish": int(counts.get("BEARISH", 0)),
            }
        )
    lines += _table(pd.DataFrame(run_rows))

    comparison = metrics.compare_runs(frame)
    lines += ["", "## Accuracy on blind hand labels", ""]
    if comparison.empty:
        lines.append("No blind hand labels yet: label articles in the dashboard's Label tab.")
    else:
        lines.append(
            "Ambiguous articles left out. Direction accuracy with its 95% Wilson interval; "
            "macro-F1 averages the three directions, so a run cannot score well by always "
            "answering neutral."
        )
        lines.append("")
        table = pd.DataFrame(
            {
                "Run": comparison["model_name"] + " · " + comparison["schema_version"],
                "Articles": comparison["articles"],
                "Direction": [
                    f"{_pct(a)} ({_pct(low)} to {_pct(high)})"
                    for a, low, high in zip(
                        comparison["direction_accuracy"], comparison["direction_low"], comparison["direction_high"]
                    )
                ],
                "Direction macro-F1": [f"{v:.2f}" for v in comparison["direction_macro_f1"]],
                "Commodity": comparison["commodity_accuracy"].map(_pct),
                "Intensity": comparison["intensity_accuracy"].map(_pct),
                "Event type": comparison["event_type_accuracy"].map(_pct),
                "Certainty": comparison["certainty_accuracy"].map(_pct),
            }
        )
        lines += _table(table)
        for run in comparison.itertuples(index=False):
            rows = metrics.select_run(frame, run.model_name, run.schema_version)
            rows = rows[rows["verified_blind"].fillna(False)]
            lines += ["", f"Direction, {run.model_name} · {run.schema_version}: hand label (rows) "
                      "against model label (columns).", ""]
            lines += _confusion(metrics.direction_confusion(rows), "Hand", "Model")

    if len(runs) >= 2:
        newest = (runs.at[0, "model_name"], runs.at[0, "schema_version"])
        previous = (runs.at[1, "model_name"], runs.at[1, "schema_version"])
        changes = metrics.direction_changes(frame, previous, newest)
        total = int(changes.to_numpy().sum())
        same = int(sum(changes.loc[d, d] for d in DIRECTIONS))
        lines += [
            "",
            f"## Direction from {previous[1]} to {newest[1]}",
            "",
            f"{total} articles annotated by both runs; the direction is the same for {same} "
            f"({same / total:.0%})." if total else "No article annotated by both runs.",
            "",
        ]
        if total:
            lines += _confusion(changes, previous[1], newest[1])

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    from dashboard import data

    loaded = data.load_annotations()
    if loaded.warning:
        print(f"WARNING: {loaded.warning}\n")
    if loaded.frame.empty:
        print("No annotations yet. Run `python run_pipeline.py` first.")
        return 1
    generated = datetime.now(timezone.utc).date().isoformat()
    text = build_report(loaded.frame, loaded.source, generated)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / "annotation_evaluation.md"
    path.write_text(text, encoding="utf-8")
    print(text)
    print(f"Written: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
