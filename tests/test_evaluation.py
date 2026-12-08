import json
from datetime import date

import httpx
import pandas as pd

from assistant import llm
from dashboard import metrics
from evaluation import annotations as annotation_eval
from evaluation import chat as chat_eval

TODAY = date(2026, 12, 7)


def intent(**fields):
    values = {"language": "it", "topic": "SUMMARY", "commodities": [], "period": "ALL",
              "direction": "ANY", "event_types": [], "keywords": []}
    values.update(fields)
    return values


def test_check_intent_compares_sets_and_keywords():
    read = llm.Intent(**intent(commodities=["LNG", "CRUDE_OIL"], keywords=["hormuz", "Iran"]))
    checks = chat_eval.check_intent(
        read, {"commodities": ["CRUDE_OIL", "LNG"], "keywords": ["Hormuz"], "period": "LAST_7_DAYS"}
    )
    assert checks == {"commodities": True, "keywords": True, "period": False}


def test_questions_file_is_valid():
    questions = chat_eval.load_questions()
    assert len(questions) >= 20
    for item in questions:
        assert item["question"] and item["expect"]
        assert set(item["expect"]) <= set(chat_eval.FIELDS)
        llm.Intent(**intent(**{k: v for k, v in item["expect"].items()}))  # valid codes only


def fake_client(readings: dict, answer: str):
    def handler(request):
        body = json.loads(request.content)
        prompt = body["messages"][0]["content"]
        if "format" in body:
            question = prompt.rsplit("Question:", 1)[1].strip()
            return httpx.Response(200, json={"message": {"content": json.dumps(intent(**readings[question]))}})
        lines = [{"message": {"content": answer}, "done": False}, {"done": True}]
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_chat_evaluation_counts_understanding_refusals_and_number_checks(annotations):
    questions = [
        {"question": "Petrolio questa settimana?", "expect": {"period": "LAST_7_DAYS", "commodities": ["CRUDE_OIL"]}},
        {"question": "Il Brent salirà domani?", "expect": {"topic": "OUT_OF_SCOPE"}},
        {"question": "Gas oggi?", "expect": {"period": "TODAY", "commodities": ["NATURAL_GAS"]}},
    ]
    readings = {
        "Petrolio questa settimana?": {"period": "LAST_7_DAYS", "commodities": ["CRUDE_OIL"]},
        "Il Brent salirà domani?": {"topic": "OUT_OF_SCOPE"},
        "Gas oggi?": {"period": "LAST_7_DAYS", "commodities": ["NATURAL_GAS"]},  # wrong period
    }
    client = fake_client(readings, "Ci sono 2 articoli, sentiment netto -0.50 [1].")
    results = chat_eval.run(questions, annotations, TODAY, answers=True, client=client)
    summary = chat_eval.summarise(results)

    assert summary["understood"] == 2
    assert summary["fields"]["period"] == (1, 2)
    assert summary["refused_when_should"] == (1, 1)
    assert summary["refused_when_should_not"] == (0, 2)
    assert summary["answers_by_model"] == 2
    text = chat_eval.report(results, summary, {"generated": "2026-12-07", "model": "m", "run": "r", "articles": 7})
    assert "Questions read as expected (every checked field) | 2 of 3 (67%)" in text
    assert "wrong: period" in text


def test_annotation_report_compares_runs_on_the_same_labels(annotations):
    v3 = annotations.copy()
    v3["schema_version"] = "v3"
    v3["classified_at"] = v3["classified_at"] + pd.Timedelta(days=1)
    v3.loc[v3["article_id"] == 2, "direction"] = "BULLISH"  # fixes the hand-labelled error
    frame = pd.concat([annotations, v3], ignore_index=True)

    comparison = metrics.compare_runs(frame).set_index("schema_version")
    assert comparison.loc["v2", "articles"] == 1 and comparison.loc["v3", "articles"] == 1

    text = annotation_eval.build_report(frame, "test data", "2026-12-07")
    assert "## Accuracy on blind hand labels" in text
    assert "## Direction from v2 to v3" in text
    assert "the direction is the same for 6 (86%)" in text
