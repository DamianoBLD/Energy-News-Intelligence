import json

import pytest
from pydantic import ValidationError

from processing.annotator import RESPONSE_SCHEMA, build_payload, derive_direction, parse_annotation


def answer(**overrides):
    base = {
        "commodity": "CRUDE_OIL",
        "reason": "Mines in Hormuz mean fewer tankers can leave the Gulf this month.",
        "effect": "LESS_SUPPLY",
        "horizon": "SHORT_TERM",
        "strength": "STRONG",
        "event_type": "SUPPLY_DISRUPTION",
        "certainty": "CLAIM_OR_FORECAST",
        "other_commodities": [],
        "countries": ["IR", "OM"],
    }
    base.update(overrides)
    return json.dumps(base)


def test_direction_comes_from_the_mechanism():
    annotation = parse_annotation(answer())
    assert annotation.direction == "BULLISH" and annotation.intensity == 2

    storage = parse_annotation(answer(commodity="NATURAL_GAS", effect="MORE_SUPPLY", strength="MODERATE"))
    assert storage.direction == "BEARISH" and storage.intensity == 1

    assert derive_direction("CRUDE_OIL", "MORE_DEMAND", "SHORT_TERM") == "BULLISH"
    assert derive_direction("CRUDE_OIL", "LESS_DEMAND", "SHORT_TERM") == "BEARISH"
    assert derive_direction("CRUDE_OIL", "PRICE_FELL", "SHORT_TERM") == "BEARISH"
    assert derive_direction("CRUDE_OIL", "MIXED", "SHORT_TERM") == "NEUTRAL"


def test_long_term_effects_and_renewables_are_neutral():
    far = parse_annotation(answer(horizon="LONG_TERM"))
    assert far.direction == "NEUTRAL" and far.intensity == 0

    wind = parse_annotation(answer(commodity="RENEWABLES", effect="MORE_SUPPLY"))
    assert wind.direction == "NEUTRAL"


def test_not_relevant_has_no_effect_and_no_other_commodities():
    annotation = parse_annotation(
        answer(commodity="NOT_RELEVANT", other_commodities=["LNG"], effect="LESS_SUPPLY")
    )
    assert annotation.effect == "NONE" and annotation.direction == "NEUTRAL"
    assert annotation.other_commodities == []


def test_countries_are_cleaned():
    annotation = parse_annotation(answer(countries=[" ir", "IR", "USA", "o1", "as", "eu", "om"]))
    assert annotation.countries == ["IR", "EU", "OM"]  # "AS" for Asia is dropped


def test_other_commodities_are_at_most_two_and_exclude_the_main_one():
    annotation = parse_annotation(
        answer(other_commodities=["CRUDE_OIL", "REFINED_PRODUCTS", "REFINED_PRODUCTS", "LNG", "COAL"])
    )
    assert annotation.other_commodities == ["REFINED_PRODUCTS", "LNG"]


def test_unknown_codes_are_rejected():
    with pytest.raises(ValidationError):
        parse_annotation(answer(commodity="MULTIPLE"))
    with pytest.raises(ValidationError):
        parse_annotation(answer(effect="BULLISH"))


def test_long_text_is_shortened():
    annotation = parse_annotation(answer(reason="word " * 300))
    assert len(annotation.reason) <= 400


def test_schema_asks_for_the_reason_before_the_effect():
    fields = list(RESPONSE_SCHEMA["properties"])
    assert fields[:5] == ["commodity", "reason", "effect", "horizon", "strength"]
    assert "direction" not in fields and "intensity" not in fields


def test_payload_uses_structured_output_without_thinking():
    payload = build_payload("Title", "x" * 5000)
    assert payload["format"] == RESPONSE_SCHEMA
    assert payload["think"] is False and payload["stream"] is False
    assert payload["options"]["temperature"] == 0
    assert "x" * 2001 not in payload["messages"][0]["content"]
