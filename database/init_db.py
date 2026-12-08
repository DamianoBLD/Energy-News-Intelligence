
from pathlib import Path

import yaml
from sqlalchemy import select

from database.connection import engine, SessionLocal
from database.models import Base, Source
from database.schema import add_missing_columns


CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "sources.yaml"


def init_db():
    # Create tables if they do not exist, then add new optional columns
    Base.metadata.create_all(bind=engine)

    for name in add_missing_columns(engine):
        print(f"COLUMN ADDED: {name}")

    print("DATABASE TABLES CREATED SUCCESSFULLY")

    for table_name in Base.metadata.tables:
        print(f"- {table_name}")

    # Load RSS sources from YAML
    with CONFIG_PATH.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    sources = config.get("sources", [])

    # Insert or update sources
    with SessionLocal() as session:
        for source_data in sources:
            existing_source = session.scalar(
                select(Source).where(
                    Source.slug == source_data["slug"]
                )
            )

            if existing_source:
                existing_source.name = source_data["name"]
                existing_source.feed_url = source_data["feed_url"]
                existing_source.active = source_data.get("active", True)

                print(f"UPDATED: {source_data['name']}")

            else:
                new_source = Source(
                    slug=source_data["slug"],
                    name=source_data["name"],
                    feed_url=source_data["feed_url"],
                    active=source_data.get("active", True),
                )

                session.add(new_source)
                print(f"INSERTED: {source_data['name']}")

        session.commit()

    print("\nRSS SOURCES REGISTERED SUCCESSFULLY")


if __name__ == "__main__":
    init_db()
