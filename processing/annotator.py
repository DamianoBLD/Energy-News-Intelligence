"""Schema v2 annotation of energy news with a local Ollama model.

One call per article returns: main commodity (plus any others affected),
expected price direction, intensity, event type, countries, certainty, a
short reason and a one-sentence summary in Italian.

The definitions match docs/labelling_guidelines.md: the model and the
person verifying by hand must judge with the same rules, otherwise the
comparison measures nothing.
"""

import os
import time
from typing import List, Literal

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator, model_validator

load_dotenv()

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
MODEL_NAME = os.getenv("OLLAMA_MODEL", "qwen3:4b-instruct")
SCHEMA_VERSION = "v2"

MAX_SUMMARY_CHARS = 2000
MAX_TEXT_CHARS = 400

Commodity = Literal[
    "CRUDE_OIL",
    "REFINED_PRODUCTS",
    "NATURAL_GAS",
    "LNG",
    "ELECTRICITY",
    "COAL",
    "NUCLEAR",
    "RENEWABLES",
    "NOT_RELEVANT",
]
Direction = Literal["BULLISH", "BEARISH", "NEUTRAL"]
EventType = Literal[
    "SUPPLY_DISRUPTION",
    "PRODUCTION_POLICY",
    "GEOPOLITICS",
    "DATA_RELEASE",
    "PRICE_MOVE",
    "REGULATION",
    "INVESTMENT",
    "WEATHER",
    "OTHER",
]
Certainty = Literal["FACT", "CLAIM_OR_FORECAST"]


class Annotation(BaseModel):
    commodity: Commodity
    other_commodities: List[Commodity] = Field(default_factory=list)
    direction: Direction
    intensity: int = Field(ge=0, le=2)
    event_type: EventType
    countries: List[str] = Field(default_factory=list)
    certainty: Certainty
    reason: str
    summary_it: str

    @field_validator("countries")
    @classmethod
    def clean_countries(cls, value):
        """Keep valid-looking ISO alpha-2 codes, uppercase, without duplicates."""

        codes = []

        for code in value:
            code = code.strip().upper()

            if len(code) == 2 and code.isalpha() and code not in codes:
                codes.append(code)

        return codes[:5]

    @field_validator("reason", "summary_it")
    @classmethod
    def shorten_text(cls, value):
        value = " ".join(value.split())

        return value[:MAX_TEXT_CHARS]

    @model_validator(mode="after")
    def apply_guideline_rules(self):
        """Consistency rules from the labelling guidelines."""

        self.other_commodities = [
            commodity
            for commodity in dict.fromkeys(self.other_commodities)
            if commodity not in (self.commodity, "NOT_RELEVANT")
        ]

        if self.commodity == "NOT_RELEVANT":
            self.direction = "NEUTRAL"
            self.other_commodities = []

        if self.direction == "NEUTRAL":
            self.intensity = 0
        elif self.intensity == 0:
            self.intensity = 1

        return self


PROMPT = """You are an analyst of energy commodity markets. Annotate the news article below.

Fields:
- commodity: the commodity whose market is most directly affected.
  CRUDE_OIL: crude production, OPEC+, crude prices, trade, inventories, tankers carrying crude.
  REFINED_PRODUCTS: gasoline, diesel, jet fuel, fuel oil, refineries and refining margins.
  NATURAL_GAS: pipeline gas, gas prices, storage, production.
  LNG: liquefied natural gas cargoes, terminals, shipments.
  ELECTRICITY: power prices, grids, transmission, generation mix, grid storage.
  COAL: coal mining, trade, coal-fired generation.
  NUCLEAR: fission, fusion, uranium. Nuclear is not renewable.
  RENEWABLES: wind, solar, hydropower, geothermal, tidal and wave power.
  NOT_RELEVANT: not about an energy commodity market (events, institutional visits, housing,
  generic policy statements, statistics methodology, battery manufacturing, lithium and other
  critical minerals). Batteries used for grid storage are ELECTRICITY.
- other_commodities: other commodities whose markets are also affected. Can be empty.
- direction: expected effect on the price of the main commodity in the next days or weeks,
  as a market participant would read the news on the day it is published.
  BULLISH: the price is likely to rise (less supply or more demand).
  BEARISH: the price is likely to fall (more supply or less demand).
  NEUTRAL: no clear short-term effect, only long-term effects, or opposite forces that balance out.
  Judge the market effect, not the tone: a refinery fire is bad news but bullish for refined products.
- intensity: 0 none, 1 moderate or local, 2 strong or global. NEUTRAL always has intensity 0.
- event_type: SUPPLY_DISRUPTION (outages, attacks, accidents, strikes),
  PRODUCTION_POLICY (OPEC+ or company output decisions), GEOPOLITICS (conflicts, sanctions,
  diplomacy), DATA_RELEASE (statistics, inventories, reports), PRICE_MOVE (market report on
  price changes), REGULATION (laws, rules, government policy), INVESTMENT (projects, loans,
  deals), WEATHER, OTHER.
- countries: ISO 3166-1 alpha-2 codes of the countries directly involved. Can be empty.
- certainty: FACT if it already happened or was officially decided; CLAIM_OR_FORECAST for
  claims, unconfirmed reports, forecasts and opinions.
- reason: one short sentence explaining the direction.
- summary_it: a one-sentence summary of the article, written in Italian.

Article title:
{title}

Article summary:
{summary}
"""

RESPONSE_SCHEMA = Annotation.model_json_schema()


def build_payload(title, summary=None):
    """Request body for Ollama /api/chat with structured output."""

    summary_text = (summary or "Not available")[:MAX_SUMMARY_CHARS]

    return {
        "model": MODEL_NAME,
        "messages": [
            {
                "role": "user",
                "content": PROMPT.format(title=title, summary=summary_text),
            }
        ],
        "format": RESPONSE_SCHEMA,
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0,
            "num_ctx": 4096,
        },
    }


def parse_annotation(content):
    """Validate the model's JSON answer and apply the guideline rules."""

    return Annotation.model_validate_json(content)


def annotate_article(title, summary=None, client=None):
    """Annotate one article. Returns (Annotation, seconds taken)."""

    own_client = client is None
    client = client or httpx.Client(timeout=180.0)

    try:
        start_time = time.perf_counter()

        response = client.post(
            f"{OLLAMA_URL}/api/chat",
            json=build_payload(title, summary),
        )
        response.raise_for_status()

        annotation = parse_annotation(response.json()["message"]["content"])

        return annotation, time.perf_counter() - start_time

    finally:
        if own_client:
            client.close()


if __name__ == "__main__":
    test_annotation, seconds = annotate_article(
        "Iran Claims Three More Tankers Hit Mines in Hormuz",
        "Iran's Revolutionary Guards claimed Friday that three oil tankers struck naval "
        "mines in the Strait of Hormuz overnight.",
    )

    print(test_annotation.model_dump_json(indent=4))
    print(f"TIME: {seconds:.1f} seconds")
