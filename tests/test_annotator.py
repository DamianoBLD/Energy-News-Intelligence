import json

import pytest
from pydantic import ValidationError

from processing.annotator import RESPONSE_SCHEMA, build_payload, parse_annotation


def answer(**overrides):
    base = {
        "commodity": "CRUDE_OIL",
        "other_commodities": [],
        "direction": "BULLISH",
        "intensity": 2,
        "event_type": "SUPPLY_DISRUPTION",
        "countries": ["IR", "OM"],
        "certainty": "CLAIM_OR_FORECAST",
        "reason": "Mines in Hormuz threaten crude flows.",
        "summary_it": "L'Iran dice che tre petroliere hanno urtato mine a Hormuz.",
    }
    base.update(overrides)
    return json.dumps(base)


def test_valid_answer():
    annotation = parse_annotation(answer())
    assert annotation.commodity == "CRUDE_OIL"
    assert annotation.direction == "BULLISH" and annotation.intensity == 2
    assert annotation.countries == ["IR", "OM"]


def test_countries_are_cleaned():
    annotation = parse_annotation(answer(countries=[" ir", "IR", "USA", "o1", "om"]))
    assert annotation.countries == ["IR", "OM"]


def test_not_relevant_is_always_neutral():
    annotation = parse_annotation(
        answer(commodity="NOT_RELEVANT", other_commodities=["LNG"], direction="BEARISH")
    )
    assert annotation.direction == "NEUTRAL"
    assert annotation.intensity == 0
    assert annotation.other_commodities == []


def test_intensity_follows_direction():
    assert parse_annotation(answer(direction="NEUTRAL", intensity=2)).intensity == 0
    assert parse_annotation(answer(direction="BEARISH", intensity=0)).intensity == 1


def test_other_commodities_exclude_main_and_duplicates():
    annotation = parse_annotation(
        answer(other_commodities=["CRUDE_OIL", "REFINED_PRODUCTS", "REFINED_PRODUCTS"])
    )
    assert annotation.other_commodities == ["REFINED_PRODUCTS"]


def test_unknown_category_is_rejected():
    with pytest.raises(ValidationError):
        parse_annotation(answer(commodity="MULTIPLE"))


def test_long_text_is_shortened():
    annotation = parse_annotation(answer(reason="word " * 300))
    assert len(annotation.reason) <= 400


def test_payload_uses_structured_output_without_thinking():
    payload = build_payload("Title", "x" * 5000)
    assert payload["format"] == RESPONSE_SCHEMA
    assert payload["think"] is False and payload["stream"] is False
    assert payload["options"]["temperature"] == 0
    assert "x" * 2001 not in payload["messages"][0]["content"]
    commodity_enum = RESPONSE_SCHEMA["properties"]["commodity"]["enum"]
    assert "NOT_RELEVANT" in commodity_enum and "MULTIPLE" not in commodity_enum
