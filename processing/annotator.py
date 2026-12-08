"""Schema v3 annotation of energy news with a local Ollama model.

What changed from v2, and why: in v2 the model chose the price direction
before writing its reason, and often contradicted itself ("attacks reduce
oil flows" labelled bearish). In v3 the model first explains what the news
does to supply or demand, then names that effect and its time horizon; the
direction and the intensity are derived from them by the code below.

One call per article returns: main commodity (plus others explicitly
affected), reason, supply/demand effect, horizon, strength, event type,
certainty and countries.

The definitions match docs/labelling_guidelines.md: the model and the person
labelling by hand must judge with the same rules, otherwise the comparison
measures nothing.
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
SCHEMA_VERSION = "v3"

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
Effect = Literal[
    "LESS_SUPPLY",
    "MORE_SUPPLY",
    "MORE_DEMAND",
    "LESS_DEMAND",
    "PRICE_ROSE",
    "PRICE_FELL",
    "MIXED",
    "NONE",
]
Horizon = Literal["SHORT_TERM", "LONG_TERM"]
Strength = Literal["MODERATE", "STRONG"]

# The rule that turns a mechanism into a price direction.
BULLISH_EFFECTS = {"LESS_SUPPLY", "MORE_DEMAND", "PRICE_ROSE"}
BEARISH_EFFECTS = {"MORE_SUPPLY", "LESS_DEMAND", "PRICE_FELL"}
# No traded price of their own: their direction is always neutral.
NO_PRICE_COMMODITIES = {"RENEWABLES", "NOT_RELEVANT"}
# Alpha-2 codes a small model tends to misuse for regions ("AS" for Asia is American Samoa).
MISUSED_CODES = {"AS", "AF", "EA"}


def derive_direction(commodity: str, effect: str, horizon: str) -> str:
    if commodity in NO_PRICE_COMMODITIES or horizon == "LONG_TERM":
        return "NEUTRAL"
    if effect in BULLISH_EFFECTS:
        return "BULLISH"
    if effect in BEARISH_EFFECTS:
        return "BEARISH"
    return "NEUTRAL"


class Annotation(BaseModel):
    """Field order matters: the model writes them in this order, so it
    reasons about the mechanism before it names it."""

    commodity: Commodity
    reason: str
    effect: Effect
    horizon: Horizon
    strength: Strength
    event_type: EventType
    certainty: Certainty
    other_commodities: List[Commodity] = Field(default_factory=list)
    countries: List[str] = Field(default_factory=list)

    @field_validator("countries")
    @classmethod
    def clean_countries(cls, value):
        """Valid-looking ISO alpha-2 codes, uppercase, without duplicates or regions."""
        codes = []
        for code in value:
            code = code.strip().upper()
            if (
                len(code) == 2
                and code.isalpha()
                and code not in MISUSED_CODES
                and code not in codes
            ):
                codes.append(code)
        return codes[:5]

    @field_validator("reason")
    @classmethod
    def shorten_text(cls, value):
        return " ".join(value.split())[:MAX_TEXT_CHARS]

    @model_validator(mode="after")
    def apply_guideline_rules(self):
        self.other_commodities = [
            commodity
            for commodity in dict.fromkeys(self.other_commodities)
            if commodity not in (self.commodity, "NOT_RELEVANT")
        ][:2]
        if self.commodity == "NOT_RELEVANT":
            self.other_commodities = []
            self.effect = "NONE"
        return self

    @property
    def direction(self) -> str:
        return derive_direction(self.commodity, self.effect, self.horizon)

    @property
    def intensity(self) -> int:
        if self.direction == "NEUTRAL":
            return 0
        return 2 if self.strength == "STRONG" else 1


PROMPT = """You are an analyst of energy commodity markets. Read the news article and fill in the
fields in this order.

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
- reason: one or two sentences on what the news does to the supply of the main commodity or
  to the demand for it, and when. Think like a trader: attacks on tankers mean less oil can be
  shipped; gas storage above normal means more gas is available; a pipeline due in 2030
  changes nothing this year.
- effect: the effect described in the reason.
  LESS_SUPPLY: less of the commodity available (outages, attacks, sanctions, output cuts,
  storage falling fast, delays to output that was due soon).
  MORE_SUPPLY: more available (higher output or exports, storage above normal, new capacity
  coming online, sanctions lifted).
  MORE_DEMAND: more consumption (cold weather, growth, higher imports by a large buyer).
  LESS_DEMAND: less consumption (mild weather, recession fears, switching to other fuels).
  PRICE_ROSE or PRICE_FELL: the article mainly reports that prices went up or down.
  MIXED: forces in both directions of similar weight.
  NONE: no effect on supply or demand (statements, events, methodology, research).
- horizon: SHORT_TERM if the change happens or is expected within the next 12 months,
  LONG_TERM if it is further away (new projects, plans for 2030, long-term targets).
- strength: STRONG only if the news can move the benchmark price on the day it comes out
  (attacks on major routes, OPEC+ decisions, outages at large facilities, major sanctions);
  otherwise MODERATE.
- event_type: SUPPLY_DISRUPTION (outages, attacks, accidents, strikes),
  PRODUCTION_POLICY (OPEC+ or company output decisions), GEOPOLITICS (conflicts, sanctions,
  diplomacy), DATA_RELEASE (statistics, inventories, reports, forecasts by agencies or banks),
  PRICE_MOVE (market report on price changes), REGULATION (laws, rules, government policy),
  INVESTMENT (projects, loans, deals), WEATHER (actual weather events and temperatures), OTHER.
- certainty: FACT if it already happened or was officially decided, including published
  statistics; CLAIM_OR_FORECAST for claims, unconfirmed reports, forecasts and opinions.
- other_commodities: at most two other commodities whose markets the article explicitly says
  are affected. Usually empty.
- countries: ISO 3166-1 alpha-2 codes of the countries directly involved, at most five. Use EU
  for the European Union as a whole. Never use codes for regions such as Asia. Can be empty.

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
    print(f"DIRECTION: {test_annotation.direction} | INTENSITY: {test_annotation.intensity}")
    print(f"TIME: {seconds:.1f} seconds")
