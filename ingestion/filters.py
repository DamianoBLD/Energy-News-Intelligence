"""Keyword pre-filter: does an article concern energy commodity markets?

Keywords are matched as whole words, so "coal" no longer fires on "coalition"
and "oil" no longer fires on "soil". The generic word "energy" is not enough
on its own any more: an article needs at least one commodity-specific term.
The LLM annotation is the second gate (category NOT_RELEVANT).
"""

import re

COMMODITY_KEYWORDS = {
    "CRUDE_OIL": ["oil", "crude", "petroleum", "brent", "wti", "opec", "tanker"],
    "REFINED_PRODUCTS": [
        "refinery",
        "refineries",
        "refining",
        "gasoline",
        "diesel",
        "jet fuel",
        "fuel oil",
        "kerosene",
    ],
    "NATURAL_GAS": ["natural gas", "gas", "pipeline"],
    "LNG": ["lng", "liquefied natural gas"],
    # "power" covers power generation, power plants, power prices and the verb
    # ("to power homes"): in energy feeds it almost always means electricity
    "ELECTRICITY": ["electricity", "power", "grid"],
    "COAL": ["coal"],
    "NUCLEAR": ["nuclear", "uranium", "reactor"],
    "RENEWABLES": [
        "renewable",
        "wind",
        "solar",
        "photovoltaic",
        "hydropower",
        "geothermal",
        "tidal",
    ],
}


def _keyword_pattern(keyword):
    # Multi-word keywords tolerate any whitespace between the words
    return r"\s+".join(re.escape(word) for word in keyword.split())


_ALL_KEYWORDS = sorted(
    {keyword for keywords in COMMODITY_KEYWORDS.values() for keyword in keywords},
    key=len,
    reverse=True,
)

# Whole words only, with optional plural ("pipelines", "gases", "renewables")
_PATTERN = re.compile(
    r"\b(?:" + "|".join(_keyword_pattern(k) for k in _ALL_KEYWORDS) + r")(?:s|es)?\b",
    re.IGNORECASE,
)


def matched_keywords(title, summary=None):
    """Return the distinct keywords found in the article, lowercased."""

    text = f"{title} {summary or ''}"

    return sorted({" ".join(match.group(0).lower().split()) for match in _PATTERN.finditer(text)})


def is_energy_article(title, summary=None):
    """Check whether an article concerns energy commodity markets."""

    return _PATTERN.search(f"{title} {summary or ''}") is not None
