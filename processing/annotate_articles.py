"""Annotate the articles that have no annotation yet for the current model and schema version."""

import argparse

import httpx
from sqlalchemy import select

from database.models import Article, ArticleAnnotation
from processing.annotator import (
    MODEL_NAME,
    OLLAMA_URL,
    SCHEMA_VERSION,
    annotate_article,
)

MAX_ERRORS_IN_A_ROW = 5


def annotate_articles(limit=None, session_factory=None, client=None):
    """Annotate unprocessed articles and save the results.

    Each article is committed on its own, so an interruption never loses
    finished work and a rerun continues where it stopped.
    """

    if session_factory is None:
        from database.connection import SessionLocal

        session_factory = SessionLocal

    own_client = client is None
    client = client or httpx.Client(timeout=180.0)

    saved_count = 0
    error_count = 0
    errors_in_a_row = 0

    try:
        with session_factory() as session:
            statement = (
                select(Article.id, Article.title, Article.summary)
                .where(
                    ~Article.annotations.any(
                        (ArticleAnnotation.model_name == MODEL_NAME)
                        & (ArticleAnnotation.schema_version == SCHEMA_VERSION)
                    )
                )
                .order_by(Article.id)
            )

            if limit is not None:
                statement = statement.limit(limit)

            articles = session.execute(statement).all()

            print(f"ARTICLES TO ANNOTATE: {len(articles)}")
            print(f"MODEL: {MODEL_NAME} | SCHEMA: {SCHEMA_VERSION}")

            for article_id, title, summary in articles:
                print(f"\nANNOTATING ARTICLE ID: {article_id}")
                print(f"TITLE: {title}")

                try:
                    annotation, seconds = annotate_article(title, summary, client)

                except httpx.ConnectError as error:
                    raise RuntimeError(
                        f"Ollama is not reachable at {OLLAMA_URL}. Start it and retry."
                    ) from error

                except Exception as error:
                    error_count += 1
                    errors_in_a_row += 1
                    print(f"STATUS: ERROR - {error}")

                    if errors_in_a_row >= MAX_ERRORS_IN_A_ROW:
                        raise RuntimeError(
                            f"{MAX_ERRORS_IN_A_ROW} errors in a row, stopping. "
                            f"Last error: {error}"
                        ) from error

                    continue

                errors_in_a_row = 0

                session.add(
                    ArticleAnnotation(
                        article_id=article_id,
                        model_name=MODEL_NAME,
                        schema_version=SCHEMA_VERSION,
                        commodity=annotation.commodity,
                        other_commodities=",".join(annotation.other_commodities) or None,
                        direction=annotation.direction,
                        intensity=annotation.intensity,
                        event_type=annotation.event_type,
                        countries=",".join(annotation.countries) or None,
                        certainty=annotation.certainty,
                        reason=annotation.reason,
                        summary_it="",
                        effect=annotation.effect,
                        horizon=annotation.horizon,
                        duration_seconds=round(seconds, 2),
                    )
                )
                session.commit()
                saved_count += 1

                print(
                    f"RESULT: {annotation.commodity} | {annotation.effect}, "
                    f"{annotation.horizon} -> {annotation.direction} {annotation.intensity} | "
                    f"{annotation.event_type} | {','.join(annotation.countries) or '-'} | "
                    f"{annotation.certainty}"
                )
                print(f"TIME: {seconds:.1f} seconds")

    finally:
        if own_client:
            client.close()

    print("\n========== ANNOTATION SUMMARY ==========")
    print(f"Successfully annotated: {saved_count}")
    print(f"Errors: {error_count}")

    return {"annotated": saved_count, "errors": error_count}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Annotate articles with the local Ollama model (current schema version)."
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of articles to annotate.",
    )

    args = parser.parse_args()

    annotate_articles(limit=args.limit)
