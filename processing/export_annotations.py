"""Export schema v2 annotations to CSV for manual verification in Excel."""

from pathlib import Path

import pandas as pd
from sqlalchemy import select

from database.models import Article, ArticleAnnotation, Source


EXPORT_DIR = Path(__file__).resolve().parent.parent / "data" / "exports"
EXPORT_FILE = EXPORT_DIR / "article_annotations.csv"


def export_annotations(session_factory=None, export_file=EXPORT_FILE):
    if session_factory is None:
        from database.connection import SessionLocal

        session_factory = SessionLocal

    export_file = Path(export_file)
    export_file.parent.mkdir(parents=True, exist_ok=True)

    with session_factory() as session:
        statement = (
            select(
                Article.id.label("article_id"),
                Source.name.label("source"),
                Article.published_at,
                Article.title,
                Article.summary,
                ArticleAnnotation.commodity,
                ArticleAnnotation.other_commodities,
                ArticleAnnotation.direction,
                ArticleAnnotation.intensity,
                ArticleAnnotation.event_type,
                ArticleAnnotation.countries,
                ArticleAnnotation.certainty,
                ArticleAnnotation.reason,
                ArticleAnnotation.summary_it,
                ArticleAnnotation.model_name,
                ArticleAnnotation.schema_version,
                ArticleAnnotation.duration_seconds,
                ArticleAnnotation.classified_at,
                ArticleAnnotation.verified_commodity,
                ArticleAnnotation.verified_direction,
                ArticleAnnotation.verified_intensity,
                ArticleAnnotation.verified_event_type,
                ArticleAnnotation.verified_countries,
                ArticleAnnotation.verified_certainty,
                ArticleAnnotation.verified_ambiguous,
                ArticleAnnotation.verified_blind,
                ArticleAnnotation.verification_note,
                ArticleAnnotation.verified_at,
            )
            .join(ArticleAnnotation, Article.id == ArticleAnnotation.article_id)
            .join(Source, Article.source_id == Source.id)
            .order_by(Article.id)
        )

        results = session.execute(statement).mappings().all()

    if not results:
        print("No annotations found.")
        return 0

    dataframe = pd.DataFrame(results)

    dataframe.to_csv(
        export_file,
        index=False,
        encoding="utf-8-sig",
    )

    print("EXPORT COMPLETED SUCCESSFULLY")
    print(f"Annotations exported: {len(dataframe)}")
    print(f"File: {export_file}")

    return len(dataframe)


if __name__ == "__main__":
    export_annotations()
