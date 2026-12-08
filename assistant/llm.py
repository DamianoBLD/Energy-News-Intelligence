"""The two calls to the local model: read the question, write the answer.

The model sees the facts only when it writes the answer, and is told to copy
their numbers as they are. Everything it returns is checked by the code.
"""

from __future__ import annotations

import json
import os
from datetime import date
from typing import Iterator, List, Literal, get_args

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError, field_validator

from processing.annotator import Commodity, EventType

load_dotenv()

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
CHAT_MODEL = os.getenv("CHAT_MODEL") or os.getenv("OLLAMA_MODEL", "qwen3:4b-instruct")
KEEP_ALIVE = "30m"  # keep the model in memory between questions

QueryCommodity = Literal[tuple(c for c in get_args(Commodity) if c != "NOT_RELEVANT")]
Topic = Literal[
    "SUMMARY",
    "SENTIMENT_TREND",
    "COMPARE_COMMODITIES",
    "EVENTS",
    "ARTICLES",
    "DATASET",
    "OUT_OF_SCOPE",
]
Period = Literal["TODAY", "YESTERDAY", "LAST_7_DAYS", "LAST_30_DAYS", "ALL"]
DirectionFilter = Literal["ANY", "BULLISH", "BEARISH", "NEUTRAL"]

# Words that would wrongly narrow a title search: commodity names are already
# handled by the commodity field, the rest match almost every article.
# Specific terms such as OPEC, Brent or tanker stay.
_GENERIC_WORDS = {
    "news", "notizie", "notizia", "article", "articles", "articoli", "energy", "energia",
    "market", "markets", "mercato", "mercati", "price", "prices", "prezzo", "prezzi",
    "oil", "crude", "crude oil", "petroleum", "petrolio", "greggio", "gas", "natural gas",
    "gas naturale", "lng", "gnl", "electricity", "power", "elettricità", "elettricita",
    "coal", "carbone", "nuclear", "nucleare", "renewables", "renewable", "rinnovabili",
    "wind", "eolico", "solar", "solare", "refined products", "raffinati", "fuel", "fuels",
    "carburanti", "gasoline", "benzina", "diesel", "commodity", "commodities",
}


class Intent(BaseModel):
    """What the question asks for, in the codes used by the annotations."""

    language: Literal["it", "en"] = Field(description="it if the question is in Italian, otherwise en")
    topic: Topic
    commodities: List[QueryCommodity]
    period: Period
    direction: DirectionFilter
    event_types: List[EventType]
    keywords: List[str]

    @field_validator("commodities", "event_types")
    @classmethod
    def unique(cls, values):
        return list(dict.fromkeys(values))

    @field_validator("event_types")
    @classmethod
    def no_other(cls, values):
        return [value for value in values if value != "OTHER"]

    @field_validator("keywords")
    @classmethod
    def specific_names_only(cls, values):
        kept = []
        for value in values:
            word = " ".join(str(value).split())[:40]
            if not word or word.lower() in _GENERIC_WORDS:
                continue
            if word.lower() not in {k.lower() for k in kept}:
                kept.append(word)
        return kept[:3]


def default_intent(question: str) -> Intent:
    """Used when the model's answer cannot be read: a general summary."""
    return Intent(
        language=guess_language(question),
        topic="SUMMARY",
        commodities=[],
        period="ALL",
        direction="ANY",
        event_types=[],
        keywords=[],
    )


def guess_language(text: str) -> str:
    words = set(text.lower().replace("?", " ").replace("'", " ").split())
    italian = {"il", "lo", "la", "le", "gli", "di", "del", "della", "che", "cosa", "come",
               "quali", "quale", "quanti", "sono", "è", "notizie", "oggi", "ieri", "settimana"}
    english = {"the", "what", "which", "how", "is", "are", "news", "today", "week", "about"}
    return "en" if len(words & english) > len(words & italian) else "it"


INTENT_PROMPT = """You turn a question about energy market news into search settings for a database.
Do not answer the question.

The database holds energy news articles. Each article has a date, a main commodity, the price
direction a language model expects from it (bullish, bearish or neutral) and an event type.
Today is {today}.

Fields:
- language: "it" if the question is written in Italian, otherwise "en".
- topic:
  SUMMARY: what happened, the main news, a general overview.
  SENTIMENT_TREND: how the sentiment or the expected direction changed over time.
  COMPARE_COMMODITIES: which commodities are more bullish or bearish, comparisons between markets.
  EVENTS: which kinds of events dominate (supply disruptions, regulation, geopolitics...).
  ARTICLES: a list of specific articles or headlines.
  DATASET: the labelled dataset, hand checks, model accuracy, annotation speed.
  OUT_OF_SCOPE: anything else, including price forecasts, trading advice and questions that
  are not about energy news.
- commodities: only the commodities the question names, otherwise empty. Oil means CRUDE_OIL,
  gasoline and diesel mean REFINED_PRODUCTS, gas means NATURAL_GAS, power means ELECTRICITY,
  wind and solar mean RENEWABLES.
- period: TODAY, YESTERDAY, LAST_7_DAYS (this week, the last few days), LAST_30_DAYS (this month),
  ALL (no period named).
- direction: BULLISH, BEARISH or NEUTRAL only if the question asks for that kind of news,
  otherwise ANY.
- event_types: only the kinds of event the question names, otherwise empty.
- keywords: names of places, companies, organisations or people to look for in the articles
  (Hormuz, OPEC, Lukoil, Germany). Never commodity names or generic words. Usually empty.
{previous}
Question: {question}
"""

ANSWER_PROMPT = """You are the assistant of an energy news dashboard. Answer the question using only
the facts below.

Rules:
- Write in {language}, in 3 to 6 sentences of plain text, without headings or lists.
- Copy numbers exactly as they appear in the facts. Do not calculate, round or estimate.
- Cite articles with their number in square brackets, for example [1].
- Directions are a language model's reading of the headlines, not observed price moves: never
  present them as a price forecast and give no trading advice.
- If the facts do not answer the question, say so.

Facts:
{facts}

Question: {question}
"""


class OllamaUnavailable(RuntimeError):
    """Ollama cannot be reached or cannot run the chat model."""


def make_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(connect=5.0, read=300.0, write=30.0, pool=5.0))


def intent_payload(question: str, today: date, previous_question: str | None = None) -> dict:
    previous = ""
    if previous_question:
        previous = (
            f"\nThe previous question was: {previous_question}\n"
            "Use it only if the new question depends on it (for example \"and for gas?\").\n"
        )
    return {
        "model": CHAT_MODEL,
        "messages": [
            {
                "role": "user",
                "content": INTENT_PROMPT.format(
                    today=today.isoformat(), previous=previous, question=question.strip()
                ),
            }
        ],
        "format": Intent.model_json_schema(),
        "stream": False,
        "think": False,
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": 0, "num_ctx": 4096},
    }


def answer_payload(question: str, facts_text: str, language: str) -> dict:
    return {
        "model": CHAT_MODEL,
        "messages": [
            {
                "role": "user",
                "content": ANSWER_PROMPT.format(
                    language="Italian" if language == "it" else "English",
                    facts=facts_text,
                    question=question.strip(),
                ),
            }
        ],
        "stream": True,
        "think": False,
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": 0, "num_ctx": 6144, "num_predict": 400},
    }


def read_question(
    question: str, today: date, previous_question: str | None = None, client=None
) -> tuple[Intent, bool]:
    """Returns the intent and whether the model's answer could be read."""
    own_client = client is None
    client = client or make_client()
    try:
        response = _post(client, intent_payload(question, today, previous_question))
        content = response.json()["message"]["content"]
        return Intent.model_validate_json(content), True
    except (ValidationError, KeyError, ValueError):
        return default_intent(question), False
    finally:
        if own_client:
            client.close()


def stream_answer(question: str, facts_text: str, language: str, client=None) -> Iterator[str]:
    """Yields the answer piece by piece, as Ollama writes it."""
    own_client = client is None
    client = client or make_client()
    try:
        try:
            with client.stream(
                "POST", f"{OLLAMA_URL}/api/chat", json=answer_payload(question, facts_text, language)
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    _raise_for_status(response)
                for line in response.iter_lines():
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise OllamaUnavailable(f"Ollama error: {chunk['error']}")
                    piece = chunk.get("message", {}).get("content", "")
                    if piece:
                        yield piece
                    if chunk.get("done"):
                        break
        except httpx.TransportError as error:
            raise _unreachable(error) from error
    finally:
        if own_client:
            client.close()


def _post(client, payload) -> httpx.Response:
    try:
        response = client.post(f"{OLLAMA_URL}/api/chat", json=payload)
    except httpx.TransportError as error:
        raise _unreachable(error) from error
    _raise_for_status(response)
    return response


def _raise_for_status(response: httpx.Response) -> None:
    if response.status_code < 400:
        return
    try:
        message = response.json().get("error", response.text)
    except ValueError:
        message = response.text
    if response.status_code == 404:
        raise OllamaUnavailable(
            f"Ollama cannot find the model {CHAT_MODEL} ({message}). Run `ollama pull {CHAT_MODEL}`."
        )
    raise OllamaUnavailable(f"Ollama answered {response.status_code}: {message}")


def _unreachable(error: Exception) -> OllamaUnavailable:
    return OllamaUnavailable(
        f"Ollama is not reachable at {OLLAMA_URL} ({type(error).__name__}). Start Ollama and try again."
    )
