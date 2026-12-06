
import sys
import time

from database.init_db import init_db
from ingestion.rss_collector import collect_news
from processing.classify_articles import classify_articles
from processing.export_classifications import export_classifications


def run_stage(name, function):
    """Execute one pipeline stage and report its status."""

    print("\n" + "=" * 60)
    print(f"STARTING: {name}")
    print("=" * 60)

    start_time = time.perf_counter()

    function()

    elapsed = time.perf_counter() - start_time

    print(f"\nCOMPLETED: {name}")
    print(f"TIME: {elapsed:.2f} seconds")


def run_pipeline():
    """Execute the complete commodity news pipeline."""

    start_time = time.perf_counter()

    print("\n" + "#" * 60)
    print("COMMODITY - FULL PIPELINE")
    print("#" * 60)

    try:
        run_stage("DATABASE INITIALIZATION", init_db)
        run_stage("RSS INGESTION", collect_news)
        run_stage("ARTICLE CLASSIFICATION", classify_articles)
        run_stage("CSV EXPORT", export_classifications)

    except KeyboardInterrupt:
        print("\n\nPIPELINE INTERRUPTED BY USER.")
        sys.exit(130)

    except Exception as error:
        print("\n" + "!" * 60)
        print("PIPELINE FAILED")
        print(f"ERROR: {error}")
        print("!" * 60)
        sys.exit(1)

    elapsed = time.perf_counter() - start_time

    print("\n" + "#" * 60)
    print("PIPELINE COMPLETED SUCCESSFULLY")
    print(f"TOTAL TIME: {elapsed:.2f} seconds")
    print("#" * 60)


if __name__ == "__main__":
    run_pipeline()
