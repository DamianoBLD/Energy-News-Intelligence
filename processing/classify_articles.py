import argparse

from sqlalchemy import select

from database.connection import SessionLocal
from database.models import Article, ArticleClassification
from processing.ollama_classifier import classify_article, MODEL_NAME


def classify_articles(limit=None):
    """Classify unprocessed articles and save results in PostgreSQL."""

    with SessionLocal() as session:

        statement = (
            select(Article.id, Article.title, Article.summary)
            .where(
                ~Article.classifications.any(
                    ArticleClassification.model_name == MODEL_NAME
                )
            )
            .order_by(Article.id)
        )

        if limit is not None:
            statement = statement.limit(limit)

        articles = session.execute(statement).all()

        print(f"ARTICLES TO CLASSIFY: {len(articles)}")

        if not articles:
            print("No unclassified articles found.")
            return

        saved_count = 0
        error_count = 0

        for article_id, title, summary in articles:

            print(f"\nCLASSIFYING ARTICLE ID: {article_id}")
            print(f"TITLE: {title}")

            try:
                result = classify_article(title, summary)

                classification = ArticleClassification(
                    article_id=article_id,
                    commodity=result["commodity"],
                    reason=result["reason"],
                    model_name=result["model"],
                )

                session.add(classification)
                session.commit()

                saved_count += 1

                print(f"COMMODITY: {result['commodity']}")
                print(f"REASON: {result['reason']}")
                print("STATUS: SAVED")

            except Exception as error:
                session.rollback()
                error_count += 1

                print(f"STATUS: ERROR - {error}")

        print("\n========== CLASSIFICATION SUMMARY ==========")
        print(f"Successfully classified: {saved_count}")
        print(f"Errors: {error_count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Classify articles using local Ollama inference."
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of articles to classify.",
    )

    args = parser.parse_args()

    classify_articles(limit=args.limit)