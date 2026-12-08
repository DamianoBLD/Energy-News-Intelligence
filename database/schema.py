"""Small schema step that create_all() does not cover."""

from sqlalchemy import inspect, text

from database.models import Base


def add_missing_columns(bind):
    """Add nullable columns that the models define but an existing table lacks.

    create_all() creates missing tables but never changes existing ones, so a
    new optional field (for example effect and horizon in schema v3) needs
    this small step. Returns the columns added, as "table.column".
    """
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())
    added = []
    with bind.begin() as connection:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            present = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in present or not column.nullable:
                    continue
                column_type = column.type.compile(dialect=bind.dialect)
                connection.execute(
                    text(f'ALTER TABLE {table.name} ADD COLUMN {column.name} {column_type}')
                )
                added.append(f"{table.name}.{column.name}")
    return added
