"""Runs streamlit_app.py headless with fake data: the page must render without errors."""

import sys
import types
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard import data


APP = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")


@pytest.fixture(autouse=True)
def clear_cache():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


@pytest.fixture(autouse=True)
def no_real_database(monkeypatch):
    """The Label tab opens database.connection: never let the tests reach a real database."""
    fake = types.ModuleType("database.connection")

    def unavailable():
        raise RuntimeError("no database in the tests")

    fake.SessionLocal = unavailable
    monkeypatch.setitem(sys.modules, "database.connection", fake)
    return fake


def test_page_renders_with_annotations(monkeypatch, annotations):
    monkeypatch.setattr(
        data, "load_annotations", lambda *args, **kwargs: data.LoadedData(annotations, "test data")
    )
    app = AppTest.from_file(APP, default_timeout=60).run()

    assert not app.exception
    shown = {metric.label: metric.value for metric in app.metric}
    assert shown["Articles"] == "6"  # the not-relevant article is hidden by default
    assert shown["Checked by hand"] == "3"
    assert not app.error


def test_including_not_relevant_updates_the_counts(monkeypatch, annotations):
    monkeypatch.setattr(
        data, "load_annotations", lambda *args, **kwargs: data.LoadedData(annotations, "test data")
    )
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.toggle[0].set_value(True).run()

    assert not app.exception
    assert {m.label: m.value for m in app.metric}["Articles"] == "7"


def test_page_explains_when_there_is_no_data(monkeypatch):
    def unavailable(*args, **kwargs):
        raise data.DataUnavailable("PostgreSQL is not reachable. Run `docker compose up -d`.")

    monkeypatch.setattr(data, "load_annotations", unavailable)
    app = AppTest.from_file(APP, default_timeout=60).run()

    assert not app.exception
    assert "docker compose up -d" in app.error[0].value


def test_weekly_view_and_single_commodity_trend(monkeypatch, annotations):
    monkeypatch.setattr(
        data, "load_annotations", lambda *args, **kwargs: data.LoadedData(annotations, "test data")
    )
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.button_group[0].set_value("week").run()
    app.selectbox(key="trend_commodity").set_value("NATURAL_GAS").run()

    assert not app.exception
    assert not app.error


def test_chat_answers_with_sources_and_checked_numbers(monkeypatch, annotations):
    import json

    import httpx

    from assistant import llm

    def fake_ollama(request):
        body = json.loads(request.content)
        if "format" in body:
            content = json.dumps({
                "language": "it", "topic": "COMPARE_COMMODITIES", "commodities": [],
                "period": "ALL", "direction": "ANY", "event_types": [], "keywords": [],
            })
            return httpx.Response(200, json={"message": {"content": content}})
        lines = [
            {"message": {"content": "In archivio 6 articoli, "}, "done": False},
            {"message": {"content": "con un prestito da $2.8B [1]."}, "done": False},
            {"done": True},
        ]
        return httpx.Response(200, content="\n".join(json.dumps(line) for line in lines).encode())

    monkeypatch.setattr(
        data, "load_annotations", lambda *args, **kwargs: data.LoadedData(annotations, "test data")
    )
    monkeypatch.setattr(llm, "make_client", lambda: httpx.Client(transport=httpx.MockTransport(fake_ollama)))

    app = AppTest.from_file(APP, default_timeout=60).run()
    app.chat_input(key="chat_input").set_value("Quali commodity sono più rialziste?").run()

    assert not app.exception
    texts = [m.value for m in app.markdown]
    # 2.8 is not in the facts: the model's text is replaced by the plain summary.
    assert any(t.startswith("Tutte le commodity in tutto l'archivio: 6 articoli") for t in texts)
    assert any("numbers that are not in the data (2.8)" in w.value for w in app.warning)
    assert any(e.label.startswith("Sources (") for e in app.expander)

    # The exchange stays on screen after the next rerun.
    app.run()
    assert any(t.startswith("Tutte le commodity in tutto l'archivio") for t in [m.value for m in app.markdown])


def test_label_tab_saves_a_blind_label(monkeypatch, annotations, no_real_database):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from database.models import Article, Base, HumanLabel, Source

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        source = Source(slug="s", name="OilPrice", feed_url="https://example.com/rss")
        session.add(Article(source=source, title="Tankers hit mines", url="https://example.com/1"))
        session.commit()
    no_real_database.SessionLocal = factory
    monkeypatch.setattr(
        data, "load_annotations", lambda *args, **kwargs: data.LoadedData(annotations, "test data")
    )

    app = AppTest.from_file(APP, default_timeout=60).run()
    boxes = {box.label: box for box in app.selectbox}
    boxes["Main commodity"].set_value("CRUDE_OIL")
    boxes["Event type"].set_value("SUPPLY_DISRUPTION")
    radios = {radio.label: radio for radio in app.radio}
    radios["Expected price direction"].set_value("BULLISH")
    radios["Intensity"].set_value(2)
    radios["Certainty"].set_value("CLAIM_OR_FORECAST")
    next(b for b in app.button if b.label == "Save and next").click().run()

    assert not app.exception
    with factory() as session:
        label = session.get(HumanLabel, 1)
        assert (label.commodity, label.direction, label.intensity, label.blind) == (
            "CRUDE_OIL", "BULLISH", 2, True
        )
