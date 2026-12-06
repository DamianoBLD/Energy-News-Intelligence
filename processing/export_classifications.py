
from pathlib import Path

import pandas as pd
from sqlalchemy import select

from database.connection import SessionLocal
from database.models import Article, ArticleClassification, Source


EXPORT_DIR = Path(__file__).resolve().parent.parent / "data" / "exports"
EXPORT_FILE = EXPORT_DIR / "article_classifications.csv"


def export_classifications():
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    with SessionLocal() as session:
        statement = (
            select(
                Article.id.label("article_id"),
                Article.title,
                Article.summary,
                Source.name.label("source"),
                Article.published_at,
                ArticleClassification.commodity,
                ArticleClassification.reason,
                ArticleClassification.model_name,
                ArticleClassification.classified_at,
                ArticleClassification.verified_commodity,
                ArticleClassification.verified_at,
            )
            .join(
                ArticleClassification,
                Article.id == ArticleClassification.article_id,
            )
            .join(
                Source,
                Article.source_id == Source.id,
            )
            .order_by(Article.id)
        )

        results = session.execute(statement).mappings().all()

        if not results:
            print("No classifications found.")
            return

        dataframe = pd.DataFrame(results)

        dataframe.to_csv(
            EXPORT_FILE,
            index=False,
            encoding="utf-8-sig",
        )

        print("EXPORT COMPLETED SUCCESSFULLY")
        print(f"Articles exported: {len(dataframe)}")
        print(f"File: {EXPORT_FILE}")


if __name__ == "__main__":
    export_classifications()
