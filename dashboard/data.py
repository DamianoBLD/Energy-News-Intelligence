"""Load the annotated articles for the dashboard.

Two sources with the same columns: the PostgreSQL database, and the CSV
written by processing/export_annotations.py, used when the database cannot
be reached (for example when Docker Desktop is not running).

This module only reads and normalises the data. It computes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import select

from database.models import Article, ArticleAnnotation, Source


CSV_EXPORT = (
    Path(__file__).resolve().parent.parent / "data" / "exports" / "article_annotations.csv"
)

ARTICLE_COLUMNS = ["article_id", "source", "published_at", "title", "url", "summary"]

ANNOTATION_COLUMNS = [
    "commodity",
    "other_commodities",
    "direction",
    "intensity",
    "event_type",
    "countries",
    "certainty",
    "reason",
    "summary_it",
    "model_name",
    "schema_version",
    "duration_seconds",
    "classified_at",
    "verified_commodity",
    "verified_direction",
    "verified_intensity",
    "verified_event_type",
    "verified_countries",
    "verified_certainty",
    "verified_ambiguous",
    "verified_blind",
    "verification_note",
    "verified_at",
]

COLUMNS = ARTICLE_COLUMNS + ANNOTATION_COLUMNS

_DATETIME_COLUMNS = ["published_at", "classified_at", "verified_at"]
_INTEGER_COLUMNS = ["intensity", "verified_intensity"]
_BOOLEAN_COLUMNS = ["verified_ambiguous", "verified_blind"]
# Text that is always present: missing values become empty strings.
_TEXT_COLUMNS = [
    "source",
    "title",
    "url",
    "summary",
    "commodity",
    "other_commodities",
    "direction",
    "event_type",
    "countries",
    "certainty",
    "reason",
    "summary_it",
    "model_name",
    "schema_version",
]
# Hand labels: missing stays missing (NA), and an empty cell counts as missing.
_OPTIONAL_TEXT_COLUMNS = [
    "verified_commodity",
    "verified_direction",
    "verified_event_type",
    "verified_countries",
    "verified_certainty",
    "verification_note",
]


class DataUnavailable(RuntimeError):
    """Neither the database nor the CSV export could be read."""


@dataclass
class LoadedData:
    frame: pd.DataFrame
    source: str
    warning: str | None = None


def load_from_database(session_factory=None) -> pd.DataFrame:
    if session_factory is None:
        from database.connection import SessionLocal

        session_factory = SessionLocal

    statement = (
        select(
            Article.id.label("article_id"),
            Source.name.label("source"),
            Article.published_at,
            Article.title,
            Article.url,
            Article.summary,
            *(getattr(ArticleAnnotation, name) for name in ANNOTATION_COLUMNS),
        )
        .join(ArticleAnnotation, Article.id == ArticleAnnotation.article_id)
        .join(Source, Article.source_id == Source.id)
        .order_by(Article.id)
    )

    with session_factory() as session:
        rows = [dict(row) for row in session.execute(statement).mappings()]

    return prepare(pd.DataFrame(rows, columns=COLUMNS))


def load_from_csv(path=CSV_EXPORT) -> pd.DataFrame:
    frame = pd.read_csv(path, encoding="utf-8-sig", dtype=str)
    return prepare(frame)


def load_annotations(session_factory=None, csv_path=CSV_EXPORT) -> LoadedData:
    """Read from PostgreSQL; fall back to the last CSV export if that fails."""
    try:
        return LoadedData(load_from_database(session_factory), "PostgreSQL")
    except Exception as error:  # .env missing, Docker off, driver missing...
        reason = _short_reason(error)
        csv_path = Path(csv_path)
        if not csv_path.exists():
            raise DataUnavailable(
                f"PostgreSQL is not reachable ({reason}) and there is no CSV export "
                f"at {csv_path}. Start Docker Desktop, then run `docker compose up -d`."
            ) from error

        written = datetime.fromtimestamp(csv_path.stat().st_mtime).strftime("%d %b %Y %H:%M")
        return LoadedData(
            load_from_csv(csv_path),
            f"CSV export ({csv_path.name})",
            f"PostgreSQL is not reachable ({reason}). Showing the last CSV export, "
            f"written {written}. Start Docker Desktop to see live data.",
        )


def prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """Same columns and types whatever the source."""
    frame = frame.copy()
    for column in COLUMNS:
        if column not in frame:
            frame[column] = pd.NA

    frame["article_id"] = pd.to_numeric(frame["article_id"]).astype("int64")

    for column in _DATETIME_COLUMNS:
        frame[column] = pd.to_datetime(
            frame[column], utc=True, errors="coerce", format="ISO8601"
        )

    for column in _INTEGER_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce").round().astype("Int64")

    frame["duration_seconds"] = pd.to_numeric(frame["duration_seconds"], errors="coerce")

    for column in _BOOLEAN_COLUMNS:
        frame[column] = frame[column].map(_to_bool).astype("boolean")

    for column in _TEXT_COLUMNS:
        frame[column] = frame[column].fillna("").astype(str)

    for column in _OPTIONAL_TEXT_COLUMNS:
        values = frame[column].astype("string").str.strip()
        frame[column] = values.mask(values == "")

    return frame[COLUMNS]


def _to_bool(value):
    if value is None or value is pd.NA or value != value:
        return pd.NA
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    return pd.NA


def _short_reason(error: Exception) -> str:
    text = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
    return text if len(text) <= 160 else text[:157] + "..."
