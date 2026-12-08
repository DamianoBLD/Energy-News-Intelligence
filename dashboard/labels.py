"""Display names, order and colours for the codes stored by the annotator."""

DIRECTIONS = ["BULLISH", "NEUTRAL", "BEARISH"]

DIRECTION_LABELS = {
    "BULLISH": "Bullish",
    "NEUTRAL": "Neutral",
    "BEARISH": "Bearish",
}

# Diverging pair (blue up, red down) with a grey midpoint, readable with
# colour-vision deficiencies. Neutral grey is under 3:1 on a white
# background, so every chart also names it in the legend and the tooltip.
DIRECTION_COLORS = {
    "BULLISH": "#257de0",
    "NEUTRAL": "#9c9c9c",
    "BEARISH": "#ec4647",
}

# Stacking order: bearish at the bottom, bullish on top.
DIRECTION_STACK_RANK = {"BEARISH": 0, "NEUTRAL": 1, "BULLISH": 2}

COMMODITY_LABELS = {
    "CRUDE_OIL": "Crude oil",
    "REFINED_PRODUCTS": "Refined products",
    "NATURAL_GAS": "Natural gas",
    "LNG": "LNG",
    "ELECTRICITY": "Electricity",
    "COAL": "Coal",
    "NUCLEAR": "Nuclear",
    "RENEWABLES": "Renewables",
    "NOT_RELEVANT": "Not relevant",
}

EVENT_LABELS = {
    "SUPPLY_DISRUPTION": "Supply disruption",
    "PRODUCTION_POLICY": "Production policy",
    "GEOPOLITICS": "Geopolitics",
    "DATA_RELEASE": "Data release",
    "PRICE_MOVE": "Price move",
    "REGULATION": "Regulation",
    "INVESTMENT": "Investment",
    "WEATHER": "Weather",
    "OTHER": "Other",
}

CERTAINTY_LABELS = {
    "FACT": "Fact",
    "CLAIM_OR_FORECAST": "Claim or forecast",
}


def _label(mapping, code):
    """Known codes get their display name; new codes (a later schema) stay readable."""
    if code is None or code != code:  # None or NaN
        return ""
    code = str(code)
    return mapping.get(code, code.replace("_", " ").capitalize())


def direction_label(code):
    return _label(DIRECTION_LABELS, code)


def commodity_label(code):
    return _label(COMMODITY_LABELS, code)


def event_label(code):
    return _label(EVENT_LABELS, code)


def certainty_label(code):
    return _label(CERTAINTY_LABELS, code)
