from datetime import date

import pandas as pd
import pytest

from dashboard import charts, metrics


def test_signed_score_uses_direction_and_intensity(annotations):
    scores = dict(zip(annotations["article_id"], metrics.signed_score(annotations)))
    assert scores[1] == 2.0
    assert scores[2] == -1.0
    assert scores[4] == 0.0


def test_filters_drop_not_relevant_unless_asked(annotations):
    assert 6 not in set(metrics.apply_filters(annotations)["article_id"])
    assert 6 in set(metrics.apply_filters(annotations, include_not_relevant=True)["article_id"])


def test_filters_by_commodity_source_and_utc_day(annotations):
    gas = metrics.apply_filters(annotations, commodities=["NATURAL_GAS"])
    assert set(gas["article_id"]) == {3, 4}

    eia = metrics.apply_filters(annotations, sources=["EIA"])
    assert set(eia["article_id"]) == {3, 4}

    # Both ends included; the undated article only goes when a date is set.
    week = metrics.apply_filters(annotations, start=date(2026, 12, 1), end=date(2026, 12, 6))
    assert set(week["article_id"]) == {2, 3}
    assert 7 in set(metrics.apply_filters(annotations)["article_id"])


def test_weeks_start_on_monday(annotations):
    starts = metrics.period_start(annotations["published_at"].dropna(), "week")
    by_id = dict(zip(annotations.dropna(subset=["published_at"])["article_id"], starts))
    assert by_id[1] == pd.Timestamp("2026-11-30")  # Monday
    assert by_id[3] == pd.Timestamp("2026-11-30")  # Sunday 6 December, same week
    assert by_id[4] == pd.Timestamp("2026-12-07")  # next Monday


def test_period_rejects_unknown_granularity(annotations):
    with pytest.raises(ValueError):
        metrics.period_start(annotations["published_at"], "month")


def test_summary_and_net_sentiment(annotations):
    relevant = metrics.apply_filters(annotations)
    totals = metrics.summary(relevant)
    assert totals["articles"] == 6
    assert (totals["bullish"], totals["neutral"], totals["bearish"]) == (3, 1, 2)
    assert totals["net_sentiment"] == pytest.approx((2 - 1 - 2 + 0 + 1 + 2) / 6)
    assert totals["claims_share"] == pytest.approx(1 / 6)

    by_commodity = metrics.net_sentiment(relevant, "commodity").set_index("commodity")
    assert by_commodity.loc["CRUDE_OIL", "net_sentiment"] == pytest.approx(0.5)
    assert by_commodity.loc["NATURAL_GAS", "articles"] == 2
    assert by_commodity.loc["NATURAL_GAS", "bearish"] == 1


def test_summary_of_nothing():
    empty = metrics.summary(pd.DataFrame(columns=["direction", "intensity", "certainty"]))
    assert empty["articles"] == 0 and empty["net_sentiment"] is None


def test_articles_by_period_counts_each_direction(annotations):
    counts = metrics.articles_by_period(metrics.apply_filters(annotations), "day")
    dec7 = counts[counts["period"] == pd.Timestamp("2026-12-07")]
    assert dict(zip(dec7["direction"], dec7["articles"])) == {"NEUTRAL": 1, "BULLISH": 1}
    assert counts["articles"].sum() == 5  # the undated article has no period


def test_net_sentiment_over_time_is_sorted_by_period(annotations):
    series = metrics.net_sentiment_over_time(metrics.apply_filters(annotations), "week")
    assert list(series["period"]) == [pd.Timestamp("2026-11-30"), pd.Timestamp("2026-12-07")]
    assert series.loc[0, "net_sentiment"] == pytest.approx((2 - 1 - 2) / 3)


def test_verification_status_and_agreement(annotations):
    status = metrics.verification_status(annotations)
    assert status == {"annotated": 7, "verified": 3, "blind": 2, "ambiguous": 1}

    # Article 3 is ambiguous and left out; countries match as sets on article 1.
    everything = metrics.agreement(annotations).set_index("field")
    assert everything.loc["direction", "compared"] == 2
    assert everything.loc["direction", "agreement"] == pytest.approx(0.5)
    assert everything.loc["countries", "agreement"] == 1.0

    blind = metrics.agreement(annotations, blind_only=True).set_index("field")
    assert blind.loc["direction", "compared"] == 1
    assert blind.loc["direction", "agreement"] == 1.0


def test_direction_confusion_has_all_directions(annotations):
    table = metrics.direction_confusion(annotations)
    assert list(table.index) == ["BULLISH", "NEUTRAL", "BEARISH"]
    assert table.loc["BULLISH", "BEARISH"] == 1  # hand says bullish, model said bearish
    assert table.to_numpy().sum() == 2


def test_annotation_runs_and_cost(annotations):
    runs = metrics.annotation_runs(annotations)
    assert runs.loc[0, "articles"] == 7
    cost = metrics.annotation_cost(annotations)
    assert cost["articles"] == 6 and cost["median_seconds"] == 30.0


def test_charts_build_valid_specs(annotations):
    relevant = metrics.apply_filters(annotations)
    specs = [
        charts.articles_over_time(metrics.articles_by_period(relevant, "day"), "day"),
        charts.articles_over_time(metrics.articles_by_period(relevant, "week"), "week"),
        charts.net_sentiment_by_commodity(metrics.net_sentiment(relevant, "commodity")),
        charts.event_types(metrics.event_counts(relevant)),
        charts.net_sentiment_over_time(metrics.net_sentiment_over_time(relevant, "day"), "day"),
    ]
    for chart in specs:
        assert chart.to_dict()  # Altair validates the spec against the schema
