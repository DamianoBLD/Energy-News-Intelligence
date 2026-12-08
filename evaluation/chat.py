"""Evaluate the chat on a fixed set of test questions with the real model.

    python -m evaluation.chat              # read every question and write the answers
    python -m evaluation.chat --no-answers # only check how the questions are read (faster)

For each question in evaluation/chat_questions.yaml it measures whether the
model reads it as expected (field by field), whether out-of-scope questions
are refused, whether the written answer passes the number check, and how
long it takes. Results go to docs/results/chat_evaluation.md and .csv.
"""

from __future__ import annotations

import argparse
import statistics
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

from assistant import core, llm
from evaluation import RESULTS_DIR

QUESTIONS_FILE = Path(__file__).with_name("chat_questions.yaml")
FIELDS = ["language", "topic", "period", "commodities", "direction", "event_types", "keywords"]


def load_questions(path=QUESTIONS_FILE) -> list[dict]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["questions"]


def check_intent(intent: llm.Intent, expected: dict) -> dict[str, bool]:
    """True or False for each expected field."""
    result = {}
    for field in FIELDS:
        if field not in expected:
            continue
        wanted, got = expected[field], getattr(intent, field)
        if field in {"commodities", "event_types"}:
            result[field] = set(wanted) == set(got)
        elif field == "keywords":
            found = {k.lower() for k in got}
            result[field] = all(k.lower() in found for k in wanted)
        else:
            result[field] = wanted == got
    return result


def run(questions: list[dict], frame: pd.DataFrame, today: date, answers: bool = True, client=None) -> list[dict]:
    results = []
    for number, item in enumerate(questions, start=1):
        question, expected = item["question"], item["expect"]
        print(f"[{number}/{len(questions)}] {question}", flush=True)
        started = time.perf_counter()
        plan = core.plan(question, frame, today, item.get("previous"), client=client)
        read_seconds = time.perf_counter() - started
        checks = check_intent(plan.intent, expected)

        row = {
            "question": question,
            "previous": item.get("previous", ""),
            "expected": ", ".join(f"{k}={v}" for k, v in expected.items()),
            "read_as": ", ".join(f"{k}={getattr(plan.intent, k)}" for k in expected),
            "understood": all(checks.values()),
            "wrong_fields": ", ".join(k for k, ok in checks.items() if not ok),
            "intent_parsed": plan.intent_understood,
            "should_refuse": expected.get("topic") == "OUT_OF_SCOPE",
            "refused": plan.intent.topic == "OUT_OF_SCOPE",
            "articles": plan.facts.articles,
            "read_seconds": round(read_seconds, 1),
            "answer_by_model": False,
            "number_check_passed": None,
            "unsupported_numbers": "",
            "total_seconds": round(read_seconds, 1),
            "answer": "",
        }
        for field, ok in checks.items():
            row[f"ok_{field}"] = ok

        if answers:
            text = "".join(core.stream(plan, client=client))
            reply = core.finish(plan, text)
            row.update(
                answer_by_model=core.needs_model(plan),
                number_check_passed=(not reply.replaced) if core.needs_model(plan) else None,
                unsupported_numbers=", ".join(reply.unsupported),
                total_seconds=round(time.perf_counter() - started, 1),
                answer=reply.text,
            )
        status = "OK" if row["understood"] else f"WRONG: {row['wrong_fields']}"
        print(f"    read as {row['read_as']} -> {status} ({row['total_seconds']} s)", flush=True)
        results.append(row)
    return results


def summarise(results: list[dict]) -> dict:
    frame = pd.DataFrame(results)
    n = len(frame)
    out_of_scope = frame[frame["should_refuse"]]
    in_scope = frame[~frame["should_refuse"]]
    answered = frame[frame["answer_by_model"]]
    summary = {
        "questions": n,
        "understood": int(frame["understood"].sum()),
        "fields": {
            field: (int(frame[f"ok_{field}"].eq(True).sum()), int(frame[f"ok_{field}"].notna().sum()))
            for field in FIELDS
            if f"ok_{field}" in frame
        },
        "refused_when_should": (int(out_of_scope["refused"].sum()), len(out_of_scope)),
        "refused_when_should_not": (int(in_scope["refused"].sum()), len(in_scope)),
        "answers_by_model": len(answered),
        "number_check_passed": int(answered["number_check_passed"].eq(True).sum()),
        "median_read_seconds": float(statistics.median(frame["read_seconds"])) if n else None,
        "median_total_seconds": (
            float(statistics.median(answered["total_seconds"])) if len(answered) else None
        ),
    }
    return summary


def report(results: list[dict], summary: dict, meta: dict) -> str:
    s = summary

    def share(k, n):
        return f"{k} of {n} ({k / n:.0%})" if n else "n/a"

    lines = [
        "# Chat evaluation",
        "",
        f"Generated on {meta['generated']} with {meta['model']}, on the {meta['articles']} "
        f"articles of the annotation run {meta['run']}. Questions: "
        "`evaluation/chat_questions.yaml`, written before running the model.",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Questions read as expected (every checked field) | {share(s['understood'], s['questions'])} |",
    ]
    for field, (k, n) in s["fields"].items():
        lines.append(f"| Field `{field}` read correctly | {share(k, n)} |")
    k, n = s["refused_when_should"]
    lines.append(f"| Out-of-scope questions refused | {share(k, n)} |")
    k, n = s["refused_when_should_not"]
    lines.append(f"| In-scope questions wrongly refused | {share(k, n)} |")
    if s["answers_by_model"]:
        lines.append(
            f"| Model answers passing the number check | "
            f"{share(s['number_check_passed'], s['answers_by_model'])} |"
        )
    if s["median_read_seconds"] is not None:
        lines.append(f"| Median time to read a question | {s['median_read_seconds']:.1f} s |")
    if s["median_total_seconds"] is not None:
        lines.append(f"| Median time for a full answer | {s['median_total_seconds']:.1f} s |")

    lines += ["", "## Question by question", "", "| # | Question | Read as | Result | Number check | Seconds |", "|---|---|---|---|---|---|"]
    for number, row in enumerate(results, start=1):
        result = "ok" if row["understood"] else f"wrong: {row['wrong_fields']}"
        check = (
            "n/a" if row["number_check_passed"] is None
            else ("passed" if row["number_check_passed"] else f"failed ({row['unsupported_numbers']})")
        )
        question = row["question"].replace("|", "/")
        if row["previous"]:
            question += f" (after: {row['previous']})"
        lines.append(
            f"| {number} | {question} | {row['read_as'].replace('|', '/')} | {result} | {check} | "
            f"{row['total_seconds']} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    from dashboard import data, metrics

    parser = argparse.ArgumentParser(description="Evaluate the chat on the test questions.")
    parser.add_argument("--no-answers", action="store_true", help="only check how questions are read")
    parser.add_argument("--limit", type=int, default=None, help="evaluate only the first N questions")
    args = parser.parse_args()

    loaded = data.load_annotations()
    runs = metrics.annotation_runs(loaded.frame)
    if runs.empty:
        print("No annotations yet. Run `python run_pipeline.py` first.")
        return 1
    model, schema = runs.at[0, "model_name"], runs.at[0, "schema_version"]
    frame = metrics.select_run(loaded.frame, model, schema)
    questions = load_questions()[: args.limit]
    today = datetime.now(timezone.utc).date()

    print(f"Chat model: {llm.CHAT_MODEL}. Data: run {model} / {schema}, {len(frame)} articles.\n")
    results = run(questions, frame, today, answers=not args.no_answers)
    summary = summarise(results)
    meta = {
        "generated": today.isoformat(),
        "model": llm.CHAT_MODEL,
        "run": f"{model} / {schema}",
        "articles": len(frame),
    }
    text = report(results, summary, meta)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "chat_evaluation.md").write_text(text, encoding="utf-8")
    pd.DataFrame(results).to_csv(RESULTS_DIR / "chat_evaluation.csv", index=False, encoding="utf-8-sig")
    print("\n" + text.split("## Question by question")[0])
    print(f"Written: {RESULTS_DIR / 'chat_evaluation.md'} and chat_evaluation.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
