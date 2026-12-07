
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    feed_url: Mapped[str] = mapped_column(String(1000), unique=True, nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    articles: Mapped[list["Article"]] = relationship(back_populates="source")
    ingestion_logs: Mapped[list["IngestionLog"]] = relationship(
        back_populates="source"
    )


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    url: Mapped[str] = mapped_column(String(2000), unique=True, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    commodity: Mapped[str | None] = mapped_column(String(100), nullable=True)

    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    source: Mapped["Source"] = relationship(back_populates="articles")

    classifications: Mapped[list["ArticleClassification"]] = relationship(
        back_populates="article"
    )

    annotations: Mapped[list["ArticleAnnotation"]] = relationship(
        back_populates="article"
    )


class ArticleClassification(Base):
    __tablename__ = "article_classifications"

    __table_args__ = (
        UniqueConstraint(
            "article_id",
            "model_name",
            name="uq_article_model_classification",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id"),
        nullable=False,
    )

    commodity: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    model_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    classified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    verified_commodity: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    article: Mapped["Article"] = relationship(
        back_populates="classifications"
    )


class IngestionLog(Base):
    __tablename__ = "ingestion_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False)

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    retrieved_count: Mapped[int] = mapped_column(Integer, default=0)
    saved_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    source: Mapped["Source | None"] = relationship(
        back_populates="ingestion_logs"
    )


class ArticleAnnotation(Base):
    """Schema v2 annotation: model output and manual verification side by side.

    The model columns are never overwritten. Manual labels go into the
    verified_* columns, so the model can be measured against them later.
    Lists (other commodities, countries) are stored as comma-separated codes
    to keep the CSV export easy to edit in Excel.
    """

    __tablename__ = "article_annotations"

    __table_args__ = (
        UniqueConstraint(
            "article_id",
            "model_name",
            "schema_version",
            name="uq_article_model_schema_annotation",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id"),
        nullable=False,
    )

    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(20), nullable=False)

    # Model output
    commodity: Mapped[str] = mapped_column(String(30), nullable=False)
    other_commodities: Mapped[str | None] = mapped_column(String(200), nullable=True)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    intensity: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    countries: Mapped[str | None] = mapped_column(String(100), nullable=True)
    certainty: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    summary_it: Mapped[str] = mapped_column(Text, nullable=False)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    classified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Manual verification
    verified_commodity: Mapped[str | None] = mapped_column(String(30), nullable=True)
    verified_direction: Mapped[str | None] = mapped_column(String(10), nullable=True)
    verified_intensity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verified_event_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    verified_countries: Mapped[str | None] = mapped_column(String(100), nullable=True)
    verified_certainty: Mapped[str | None] = mapped_column(String(20), nullable=True)
    verified_ambiguous: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    verified_blind: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    verification_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    article: Mapped["Article"] = relationship(
        back_populates="annotations"
    )
