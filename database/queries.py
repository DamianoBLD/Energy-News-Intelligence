"""Queries shared by the CSV export, the dashboard and the evaluation scripts."""

from __future__ import annotations

import hashlib

from sqlalchemy import select

from database.models import Article, ArticleAnnotation, HumanLabel, Source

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
    "effect",
    "horizon",
    "model_name",
    "schema_version",
    "duration_seconds",
    "classified_at",
]

# Hand labels, named verified_* next to the model's columns.
LABEL_COLUMNS = {
    "verified_commodity": HumanLabel.commodity,
    "verified_direction": HumanLabel.direction,
    "verified_intensity": HumanLabel.intensity,
    "verified_event_type": HumanLabel.event_type,
    "verified_countries": HumanLabel.countries,
    "verified_certainty": HumanLabel.certainty,
    "verified_ambiguous": HumanLabel.ambiguous,
    "verified_blind": HumanLabel.blind,
    "verification_note": HumanLabel.note,
    "verified_at": HumanLabel.labelled_at,
}

COLUMNS = ARTICLE_COLUMNS + ANNOTATION_COLUMNS + list(LABEL_COLUMNS)


def annotations_statement():
    """One row per annotation, with its article and the article's hand label if any."""
    return (
        select(
            Article.id.label("article_id"),
            Source.name.label("source"),
            Article.published_at,
            Article.title,
            Article.url,
            Article.summary,
            *(getattr(ArticleAnnotation, name) for name in ANNOTATION_COLUMNS),
            *(column.label(name) for name, column in LABEL_COLUMNS.items()),
        )
        .join(ArticleAnnotation, Article.id == ArticleAnnotation.article_id)
        .join(Source, Article.source_id == Source.id)
        .outerjoin(HumanLabel, HumanLabel.article_id == Article.id)
        .order_by(Article.id, ArticleAnnotation.schema_version)
    )


def labelling_order(article_id: int) -> str:
    """A fixed pseudo-random order, so the labelled sample is not just the oldest
    or newest articles, and stays the same between sessions."""
    return hashlib.sha256(f"label-{article_id}".encode()).hexdigest()


def articles_for_labelling(session) -> list[dict]:
    """Every article with its hand label (or None), in labelling order."""
    rows = session.execute(
        select(
            Article.id,
            Article.title,
            Article.summary,
            Article.url,
            Article.published_at,
            Source.name,
            HumanLabel,
        )
        .join(Source, Article.source_id == Source.id)
        .outerjoin(HumanLabel, HumanLabel.article_id == Article.id)
    ).all()
    articles = [
        {
            "article_id": row[0],
            "title": row[1],
            "summary": row[2] or "",
            "url": row[3],
            "published_at": row[4],
            "source": row[5],
            "label": row[6],
        }
        for row in rows
    ]
    return sorted(articles, key=lambda article: labelling_order(article["article_id"]))


LABEL_FIELDS = ["commodity", "direction", "intensity", "event_type", "certainty", "countries",
                "ambiguous", "blind", "note"]


def save_human_label(session, article_id: int, values: dict) -> HumanLabel:
    """Create or replace the hand label of one article, applying the guideline rules."""
    values = dict(values)
    if values["commodity"] == "NOT_RELEVANT":
        values["direction"] = "NEUTRAL"
    if values["direction"] == "NEUTRAL":
        values["intensity"] = 0
    elif int(values["intensity"]) == 0:
        raise ValueError("A bullish or bearish article needs intensity 1 or 2.")

    label = session.get(HumanLabel, article_id) or HumanLabel(article_id=article_id)
    for field in LABEL_FIELDS:
        if field in values:
            setattr(label, field, values[field])
    session.add(label)
    session.commit()
    return label
