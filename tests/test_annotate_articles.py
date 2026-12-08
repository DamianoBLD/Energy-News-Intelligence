"""End-to-end test of the annotation runner: SQLite in memory and a fake Ollama."""

import json

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.models import Article, ArticleAnnotation, Base, Source
from processing.annotate_articles import annotate_articles
from processing.export_annotations import export_annotations


def fake_ollama(broken_titles=()):
    def handler(request):
        body = json.loads(request.content)
        prompt = body["messages"][0]["content"]

        if any(title in prompt for title in broken_titles):
            return httpx.Response(200, json={"message": {"content": "not json"}})

        bullish = "Mines" in prompt
        content = {
            "commodity": "CRUDE_OIL" if bullish else "NOT_RELEVANT",
            "reason": "Test reason.",
            "effect": "LESS_SUPPLY" if bullish else "NONE",
            "horizon": "SHORT_TERM",
            "strength": "STRONG",
            "event_type": "SUPPLY_DISRUPTION" if bullish else "OTHER",
            "certainty": "CLAIM_OR_FORECAST" if bullish else "FACT",
            "other_commodities": [],
            "countries": ["IR"] if bullish else [],
        }
        return httpx.Response(200, json={"message": {"content": json.dumps(content)}})

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    with factory() as session:
        source = Source(slug="test", name="Test", feed_url="https://example.com/rss")
        session.add(source)
        session.flush()
        for i, title in enumerate(
            ["Iran Claims Three More Tankers Hit Mines", "Energy Week 2027", "Broken one"]
        ):
            session.add(Article(source_id=source.id, title=title, url=f"https://example.com/{i}"))
        session.commit()

    return factory


def test_annotates_once_and_resumes(session_factory, tmp_path):
    first = annotate_articles(session_factory=session_factory, client=fake_ollama(["Broken one"]))
    assert first == {"annotated": 2, "errors": 1}

    with session_factory() as session:
        rows = session.scalars(select(ArticleAnnotation).order_by(ArticleAnnotation.article_id)).all()
        assert [(r.commodity, r.effect, r.direction, r.intensity, r.countries) for r in rows] == [
            ("CRUDE_OIL", "LESS_SUPPLY", "BULLISH", 2, "IR"),
            ("NOT_RELEVANT", "NONE", "NEUTRAL", 0, None),
        ]
        assert {r.schema_version for r in rows} == {"v3"} and {r.summary_it for r in rows} == {""}

    # A rerun only retries the article that failed
    second = annotate_articles(session_factory=session_factory, client=fake_ollama())
    assert second == {"annotated": 1, "errors": 0}

    exported = export_annotations(session_factory=session_factory, export_file=tmp_path / "a.csv")
    assert exported == 3
    header = (tmp_path / "a.csv").read_text(encoding="utf-8-sig").splitlines()[0]
    assert "verified_direction" in header and "effect" in header and "horizon" in header


def test_stops_when_ollama_is_down(session_factory):
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    client = httpx.Client(transport=httpx.MockTransport(refuse))
    with pytest.raises(RuntimeError, match="not reachable"):
        annotate_articles(session_factory=session_factory, client=client)


def test_stops_after_repeated_errors(session_factory):
    with session_factory() as session:
        source_id = session.scalar(select(Source.id))
        for i in range(6):
            session.add(Article(source_id=source_id, title=f"Broken {i}", url=f"https://x.com/{i}"))
        session.commit()

    with pytest.raises(RuntimeError, match="5 errors in a row"):
        annotate_articles(session_factory=session_factory, client=fake_ollama(["Broken"]))
