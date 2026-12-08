from datetime import datetime, timezone

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from dashboard import data
from database.models import Article, ArticleAnnotation, Base, HumanLabel, Source
from processing.export_annotations import export_annotations


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        source = Source(slug="oilprice", name="OilPrice", feed_url="https://example.com/rss")
        article = Article(
            source=source,
            title="Iran Claims Three More Tankers Hit Mines in Hormuz",
            url="https://example.com/hormuz",
            summary="Three tankers hit mines.",
            published_at=datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc),
        )
        session.add(
            ArticleAnnotation(
                article=article,
                model_name="qwen3:4b-instruct",
                schema_version="v2",
                commodity="CRUDE_OIL",
                other_commodities="REFINED_PRODUCTS",
                direction="BULLISH",
                intensity=2,
                event_type="SUPPLY_DISRUPTION",
                countries="IR,OM",
                certainty="CLAIM_OR_FORECAST",
                reason="Less oil can leave the Gulf.",
                summary_it="Tre petroliere colpite da mine.",
                duration_seconds=31.5,
            )
        )
        session.add(
            HumanLabel(
                article=article,
                commodity="CRUDE_OIL",
                direction="BULLISH",
                intensity=2,
                event_type="SUPPLY_DISRUPTION",
                certainty="CLAIM_OR_FORECAST",
                blind=True,
            )
        )
        session.commit()
    return factory


def test_database_rows_have_the_dashboard_columns(session_factory):
    frame = data.load_from_database(session_factory)
    assert list(frame.columns) == data.COLUMNS
    row = frame.iloc[0]
    assert row["source"] == "OilPrice"
    assert row["url"] == "https://example.com/hormuz"
    assert row["intensity"] == 2
    assert row["published_at"] == pd.Timestamp("2026-12-04 15:00", tz="UTC")
    assert row["verified_direction"] == "BULLISH"
    assert bool(row["verified_blind"]) is True
    assert bool(row["verified_ambiguous"]) is False
    assert pd.isna(row["verified_countries"])


def test_csv_export_loads_like_the_database(session_factory, tmp_path):
    csv_path = tmp_path / "article_annotations.csv"
    export_annotations(session_factory=session_factory, export_file=csv_path)

    from_db = data.load_from_database(session_factory)
    from_csv = data.load_from_csv(csv_path)

    assert list(from_csv.columns) == data.COLUMNS
    columns = [c for c in data.COLUMNS if c not in {"classified_at", "verified_at"}]
    pd.testing.assert_frame_equal(
        from_csv[columns].reset_index(drop=True),
        from_db[columns].reset_index(drop=True),
        check_dtype=False,
    )


def _failing_factory():
    raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def test_falls_back_to_the_csv_export_when_the_database_is_down(session_factory, tmp_path):
    csv_path = tmp_path / "article_annotations.csv"
    export_annotations(session_factory=session_factory, export_file=csv_path)

    loaded = data.load_annotations(session_factory=_failing_factory, csv_path=csv_path)

    assert loaded.source.startswith("CSV export")
    assert "PostgreSQL is not reachable" in loaded.warning
    assert len(loaded.frame) == 1


def test_reports_when_no_data_is_available(tmp_path):
    with pytest.raises(data.DataUnavailable, match="docker compose up -d"):
        data.load_annotations(session_factory=_failing_factory, csv_path=tmp_path / "missing.csv")
