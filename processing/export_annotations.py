"""Export annotations, with hand labels where they exist, to CSV for Excel."""

from pathlib import Path

import pandas as pd

from database.queries import COLUMNS, annotations_statement


EXPORT_DIR = Path(__file__).resolve().parent.parent / "data" / "exports"
EXPORT_FILE = EXPORT_DIR / "article_annotations.csv"


def export_annotations(session_factory=None, export_file=EXPORT_FILE):
    if session_factory is None:
        from database.connection import SessionLocal

        session_factory = SessionLocal

    export_file = Path(export_file)
    export_file.parent.mkdir(parents=True, exist_ok=True)

    with session_factory() as session:
        results = [dict(row) for row in session.execute(annotations_statement()).mappings()]

    if not results:
        print("No annotations found.")
        return 0

    dataframe = pd.DataFrame(results, columns=COLUMNS)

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
