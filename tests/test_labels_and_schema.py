"""Hand labels and the schema step that adds new optional columns."""

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.models import Article, Base, HumanLabel, Source
from database.queries import articles_for_labelling, save_human_label
from database.schema import add_missing_columns


def engine():
    return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


def test_missing_optional_columns_are_added_to_an_existing_table():
    db = engine()
    Base.metadata.create_all(db)
    with db.begin() as connection:  # simulate a table created before schema v3
        connection.execute(text("ALTER TABLE article_annotations DROP COLUMN effect"))
        connection.execute(text("ALTER TABLE article_annotations DROP COLUMN horizon"))

    added = add_missing_columns(db)

    assert added == ["article_annotations.effect", "article_annotations.horizon"]
    columns = {c["name"] for c in inspect(db).get_columns("article_annotations")}
    assert {"effect", "horizon"} <= columns
    assert add_missing_columns(db) == []  # running it again changes nothing


@pytest.fixture
def session_factory():
    db = engine()
    Base.metadata.create_all(db)
    factory = sessionmaker(bind=db)
    with factory() as session:
        source = Source(slug="s", name="Source", feed_url="https://example.com/rss")
        for i in range(5):
            session.add(Article(source=source, title=f"Article {i}", url=f"https://example.com/{i}"))
        session.commit()
    return factory


def label(**overrides):
    values = {
        "commodity": "CRUDE_OIL",
        "direction": "BULLISH",
        "intensity": 2,
        "event_type": "SUPPLY_DISRUPTION",
        "certainty": "FACT",
        "ambiguous": False,
        "blind": True,
        "note": None,
    }
    values.update(overrides)
    return values


def test_labelling_order_is_fixed_and_not_by_id(session_factory):
    with session_factory() as session:
        first = [a["article_id"] for a in articles_for_labelling(session)]
        second = [a["article_id"] for a in articles_for_labelling(session)]
    assert first == second
    assert sorted(first) == [1, 2, 3, 4, 5]
    assert first != [1, 2, 3, 4, 5]  # shuffled, not oldest first


def test_saving_applies_the_guideline_rules_and_replaces_earlier_labels(session_factory):
    with session_factory() as session:
        save_human_label(session, 1, label(commodity="NOT_RELEVANT", direction="BEARISH", intensity=2))
        saved = session.get(HumanLabel, 1)
        assert (saved.direction, saved.intensity) == ("NEUTRAL", 0)

        save_human_label(session, 1, label(direction="BEARISH", intensity=1, blind=False))
        saved = session.get(HumanLabel, 1)
        assert (saved.commodity, saved.direction, saved.intensity, saved.blind) == (
            "CRUDE_OIL", "BEARISH", 1, False
        )
        assert session.query(HumanLabel).count() == 1

        with pytest.raises(ValueError):
            save_human_label(session, 2, label(direction="BULLISH", intensity=0))

        labelled = {a["article_id"]: a["label"] for a in articles_for_labelling(session)}
        assert labelled[1] is not None and labelled[2] is None
