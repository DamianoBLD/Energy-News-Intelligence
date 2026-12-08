import pandas as pd
import pytest

from dashboard.data import prepare


def _article(article_id, published_at, commodity, direction, intensity, **extra):
    row = {
        "article_id": article_id,
        "source": extra.pop("source", "OilPrice"),
        "published_at": published_at,
        "title": extra.pop("title", f"Article {article_id}"),
        "url": f"https://example.com/{article_id}",
        "summary": "",
        "commodity": commodity,
        "other_commodities": "",
        "direction": direction,
        "intensity": intensity,
        "event_type": extra.pop("event_type", "SUPPLY_DISRUPTION"),
        "countries": extra.pop("countries", ""),
        "certainty": extra.pop("certainty", "FACT"),
        "reason": "Because.",
        "summary_it": "Riassunto.",
        "model_name": extra.pop("model_name", "qwen3:4b-instruct"),
        "schema_version": extra.pop("schema_version", "v2"),
        "duration_seconds": extra.pop("duration_seconds", 30.0),
        "classified_at": "2026-12-07 10:00:00+00:00",
    }
    row.update(extra)
    return row


@pytest.fixture
def annotations():
    """Seven articles over two weeks, one not relevant, one hand-checked blind."""
    rows = [
        _article(1, "2026-11-30 09:00:00+00:00", "CRUDE_OIL", "BULLISH", 2,
                 countries="IR,OM", verified_direction="BULLISH", verified_commodity="CRUDE_OIL",
                 verified_countries="OM,IR", verified_blind="True", verified_ambiguous="False"),
        _article(2, "2026-12-01 12:00:00+00:00", "CRUDE_OIL", "BEARISH", 1,
                 verified_direction="BULLISH", verified_commodity="CRUDE_OIL",
                 verified_blind="False", verified_ambiguous="False"),
        _article(3, "2026-12-06 23:30:00+00:00", "NATURAL_GAS", "BEARISH", 2,
                 source="EIA", certainty="CLAIM_OR_FORECAST",
                 verified_direction="NEUTRAL", verified_blind="True", verified_ambiguous="True"),
        _article(4, "2026-12-07 08:00:00+00:00", "NATURAL_GAS", "NEUTRAL", 0, source="EIA",
                 event_type="DATA_RELEASE"),
        _article(5, "2026-12-07 09:00:00+00:00", "RENEWABLES", "BULLISH", 1, event_type="INVESTMENT"),
        _article(6, "2026-12-07 10:00:00+00:00", "NOT_RELEVANT", "NEUTRAL", 0, event_type="OTHER"),
        _article(7, None, "COAL", "BULLISH", 2, duration_seconds=None),
    ]
    return prepare(pd.DataFrame(rows))
