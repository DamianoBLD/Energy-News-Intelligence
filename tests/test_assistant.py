import json
from datetime import date

import httpx
import pytest

from assistant import check, core, llm
from assistant.facts import build_facts, period_bounds

TODAY = date(2026, 12, 7)


def intent(**fields):
    values = {
        "language": "it",
        "topic": "SUMMARY",
        "commodities": [],
        "period": "ALL",
        "direction": "ANY",
        "event_types": [],
        "keywords": [],
    }
    values.update(fields)
    return values


class FakeOllama:
    """Answers /api/chat like Ollama: JSON for structured output, NDJSON when streaming."""

    def __init__(self, intent_fields=None, answer="", intent_content=None):
        self.intent_content = intent_content or json.dumps(intent(**(intent_fields or {})))
        self.answer = answer
        self.requests = []

    def __call__(self, request):
        body = json.loads(request.content)
        self.requests.append(body)
        if "format" in body:
            return httpx.Response(200, json={"message": {"content": self.intent_content}, "done": True})
        words = self.answer.split(" ")
        chunks = [
            {"message": {"content": word + (" " if i < len(words) - 1 else "")}, "done": False}
            for i, word in enumerate(words)
        ] + [{"message": {"content": ""}, "done": True}]
        return httpx.Response(200, content="\n".join(json.dumps(c) for c in chunks).encode())

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self))


# Reading the question ------------------------------------------------------

def test_question_becomes_a_clean_intent():
    fake = FakeOllama(
        {
            "topic": "COMPARE_COMMODITIES",
            "commodities": ["CRUDE_OIL", "CRUDE_OIL", "NATURAL_GAS"],
            "period": "LAST_7_DAYS",
            "keywords": ["Hormuz", "oil", "notizie", "hormuz", "OPEC", "Lukoil"],
        }
    )
    result, understood = llm.read_question("Petrolio e gas a Hormuz?", TODAY, client=fake.client())

    assert understood
    assert result.commodities == ["CRUDE_OIL", "NATURAL_GAS"]
    assert result.keywords == ["Hormuz", "OPEC", "Lukoil"]  # generic and commodity words dropped

    payload = fake.requests[0]
    assert payload["format"]["properties"]["topic"]["enum"][0] == "SUMMARY"
    assert "NOT_RELEVANT" not in json.dumps(payload["format"]["properties"]["commodities"])
    assert payload["think"] is False and payload["options"]["temperature"] == 0
    assert "Today is 2026-12-07" in payload["messages"][0]["content"]


def test_previous_question_is_passed_for_follow_ups():
    fake = FakeOllama()
    llm.read_question("E per il gas?", TODAY, previous_question="Com'è andato il petrolio?", client=fake.client())
    assert "Com'è andato il petrolio?" in fake.requests[0]["messages"][0]["content"]


def test_unreadable_answer_falls_back_to_a_summary():
    fake = FakeOllama(intent_content='{"topic": "SOMETHING_ELSE"}')
    result, understood = llm.read_question("Which news today?", TODAY, client=fake.client())
    assert not understood
    assert result.topic == "SUMMARY" and result.language == "en"


def test_clear_errors_when_ollama_is_down_or_the_model_is_missing():
    def down(request):
        raise httpx.ConnectError("connection refused")

    with pytest.raises(llm.OllamaUnavailable, match="not reachable"):
        llm.read_question("Oggi?", TODAY, client=httpx.Client(transport=httpx.MockTransport(down)))

    def missing(request):
        return httpx.Response(404, json={"error": "model 'qwen3:4b-instruct' not found"})

    with pytest.raises(llm.OllamaUnavailable, match="ollama pull"):
        llm.read_question("Oggi?", TODAY, client=httpx.Client(transport=httpx.MockTransport(missing)))


def test_streaming_error_is_reported():
    def failing(request):
        return httpx.Response(200, content=json.dumps({"error": "out of memory"}).encode())

    client = httpx.Client(transport=httpx.MockTransport(failing))
    with pytest.raises(llm.OllamaUnavailable, match="out of memory"):
        list(llm.stream_answer("Q", "facts", "it", client=client))


# Facts -------------------------------------------------------------------

def test_periods_are_relative_to_today():
    assert period_bounds("TODAY", TODAY) == (TODAY, TODAY)
    assert period_bounds("YESTERDAY", TODAY) == (date(2026, 12, 6), date(2026, 12, 6))
    assert period_bounds("LAST_7_DAYS", TODAY) == (date(2026, 12, 1), TODAY)
    assert period_bounds("ALL", TODAY) == (None, None)


def test_facts_follow_the_intent(annotations):
    facts = build_facts(
        annotations,
        llm.Intent(**intent(topic="COMPARE_COMMODITIES", period="LAST_7_DAYS")),
        TODAY,
    )
    # Articles 2 to 5 fall in 1-7 December; 6 is not relevant, 7 has no date.
    assert facts.articles == 4
    text = facts.text()
    assert "Articles: 4 (bullish 1, neutral 1, bearish 2)." in text
    assert "Net sentiment: -0.50" in text
    assert "- Renewables: net sentiment +1.00, 1 articles" in text
    assert facts.chart == "commodities"
    assert [s.number for s in facts.sources] == [1, 2, 3, 4]
    assert facts.sources[0].intensity == 2  # strongest signals first


def test_facts_filter_by_keyword_and_direction(annotations):
    facts = build_facts(
        annotations,
        llm.Intent(**intent(topic="ARTICLES", direction="BULLISH", keywords=["Article 5"])),
        TODAY,
    )
    assert [s.title for s in facts.sources] == ["Article 5"]
    assert facts.chart is None


def test_empty_result_names_the_latest_article(annotations):
    facts = build_facts(
        annotations, llm.Intent(**intent(period="TODAY", commodities=["NUCLEAR"])), TODAY
    )
    assert facts.articles == 0
    assert "Most recent article in the archive: 7 Dec 2026." in facts.text()


def test_dataset_facts(annotations):
    facts = build_facts(annotations, llm.Intent(**intent(topic="DATASET")), TODAY)
    text = facts.text()
    assert "Articles checked by hand: 3, of which 2 blind and 1 marked ambiguous." in text
    assert "- direction: 100% (1 of 1)" in text


# Number check ---------------------------------------------------------------

def test_number_check():
    facts = "Net sentiment: -0.50. Articles: 31 (bullish 14). Claims: 23%. [1] 7 Dec 2026"
    assert check.unsupported_numbers("Sentiment netto -0,50 su 31 articoli [1].", facts) == []
    assert check.unsupported_numbers("Il 23 % sono previsioni, 7 dicembre 2026.", facts) == []
    assert check.unsupported_numbers("Negativo, a 0.50.", facts) == []  # no sign written
    assert check.unsupported_numbers("Sentiment +0.50 e 32 articoli.", facts) == ["+0.50", "32"]


# Whole flow ------------------------------------------------------------------

def test_answer_with_numbers_from_the_facts_is_kept(annotations):
    fake = FakeOllama(
        {"topic": "COMPARE_COMMODITIES", "period": "LAST_7_DAYS"},
        answer="Nella settimana 4 articoli, sentiment netto -0.50: il gas pesa di più [1].",
    )
    reply = core.ask("Come va la settimana?", annotations, TODAY, client=fake.client())

    assert reply.generated and not reply.replaced
    assert reply.text.startswith("Nella settimana 4 articoli")
    answer_request = fake.requests[1]
    assert answer_request["stream"] is True
    assert "Net sentiment: -0.50" in answer_request["messages"][0]["content"]


def test_answer_with_an_invented_number_is_replaced(annotations):
    fake = FakeOllama(
        {"topic": "SUMMARY", "period": "LAST_7_DAYS"},
        answer="Il sentiment è salito del 15% rispetto alla settimana prima.",
    )
    reply = core.ask("Com'è andata?", annotations, TODAY, client=fake.client())

    assert reply.replaced and not reply.generated
    assert reply.unsupported == ["15%"]
    assert reply.text.startswith("Tutte le commodity dal 1 dic 2026 al 7 dic 2026: 4 articoli")


def test_out_of_scope_and_empty_results_do_not_call_the_model_twice(annotations):
    fake = FakeOllama({"topic": "OUT_OF_SCOPE"})
    reply = core.ask("Domani il Brent sale?", annotations, TODAY, client=fake.client())
    assert "Non faccio previsioni di prezzo" in reply.text
    assert len(fake.requests) == 1

    fake = FakeOllama({"period": "TODAY", "commodities": ["NUCLEAR"], "language": "en"})
    reply = core.ask("Nuclear news today?", annotations, TODAY, client=fake.client())
    assert reply.text.startswith("No article matches this request")
    assert len(fake.requests) == 1


def test_every_chart_kind_builds(annotations):
    for topic in ["SUMMARY", "SENTIMENT_TREND", "COMPARE_COMMODITIES", "EVENTS"]:
        facts = build_facts(annotations, llm.Intent(**intent(topic=topic)), TODAY)
        assert core.build_chart(facts).to_dict()
