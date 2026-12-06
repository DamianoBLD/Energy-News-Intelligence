
import calendar
import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import (
    parse_qsl,
    urlencode,
    urlsplit,
    urlunsplit,
)
from zoneinfo import ZoneInfo

import feedparser
import httpx
from sqlalchemy import select

from database.connection import SessionLocal
from database.models import Article, Source


ROME_TZ = ZoneInfo("Europe/Rome")

HEADERS = {
    "User-Agent": "CommodityMarketIntelligence/0.1 (RSS reader)"
}

LOOKBACK_DAYS = 30

ENERGY_KEYWORDS = [
    "oil",
    "crude",
    "petroleum",
    "brent",
    "wti",
    "natural gas",
    "lng",
    "liquefied natural gas",
    "electricity",
    "power generation",
    "coal",
    "refinery",
    "refineries",
    "gasoline",
    "diesel",
    "fuel oil",
    "opec",
    "pipeline",
    "energy",
    "nuclear",
    "renewable energy",
    "wind power",
    "solar power",
]

TRACKING_PARAMETERS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}


def normalize_url(url):
    """Normalize URLs to improve article deduplication."""

    if not url:
        return None

    parts = urlsplit(url.strip())

    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None

    query_parameters = [
        (key, value)
        for key, value in parse_qsl(
            parts.query,
            keep_blank_values=True,
        )
        if not key.lower().startswith("utm_")
        and key.lower() not in TRACKING_PARAMETERS
    ]

    normalized_path = parts.path.rstrip("/") or "/"

    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            normalized_path,
            urlencode(query_parameters),
            "",
        )
    )


def clean_summary(text):
    """Remove HTML markup and normalize whitespace."""

    if not text:
        return None

    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"\s+", " ", text).strip()

    return text[:5000] or None


def get_published_datetime(entry):
    """Convert RSS publication date to an aware UTC datetime."""

    parsed_date = (
        entry.get("published_parsed")
        or entry.get("updated_parsed")
    )

    if not parsed_date:
        return None

    timestamp = calendar.timegm(parsed_date)

    return datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc,
    )


def is_energy_article(title, summary):
    """Check whether an article concerns energy markets."""

    text = f"{title} {summary or ''}".lower()

    return any(
        keyword in text
        for keyword in ENERGY_KEYWORDS
    )


def is_published_within_last_k_days(published_at, k):
    """Check whether an article was published within the last k days."""

    if published_at is None:
        return False

    if not isinstance(k, (int, float)) or isinstance(k, bool) or k <= 0:
        raise ValueError("k must be a positive number.")

    if published_at.tzinfo is None:
        raise ValueError("published_at must be timezone-aware.")

    now = datetime.now(ROME_TZ)
    published_local = published_at.astimezone(ROME_TZ)

    age = now - published_local

    return timedelta(0) <= age <= timedelta(days=k)


def collect_source(client, source, session, k):
    """Download, filter and save articles from one RSS source."""

    retrieved_count = 0
    saved_count = 0
    duplicate_count = 0
    filtered_count = 0

    seen_urls = set()

    print(f"\nSOURCE: {source.name}")

    try:
        response = client.get(source.feed_url)
        response.raise_for_status()

        parsed_feed = feedparser.parse(response.content)

        if parsed_feed.bozo and not parsed_feed.entries:
            raise ValueError(
                f"Invalid RSS feed: {parsed_feed.bozo_exception}"
            )

        retrieved_count = len(parsed_feed.entries)

        for entry in parsed_feed.entries:
            title = entry.get("title", "").strip()
            normalized_url = normalize_url(entry.get("link"))

            if not title or not normalized_url:
                filtered_count += 1
                continue

            if normalized_url in seen_urls:
                duplicate_count += 1
                continue

            seen_urls.add(normalized_url)

            published_at = get_published_datetime(entry)

            if not is_published_within_last_k_days(published_at, k):
                filtered_count += 1
                continue

            summary = clean_summary(
                entry.get("summary") or entry.get("description")
            )

            if not is_energy_article(title, summary):
                filtered_count += 1
                continue

            existing_article = session.scalar(
                select(Article.id).where(
                    Article.url == normalized_url
                )
            )

            if existing_article is not None:
                duplicate_count += 1
                continue

            article = Article(
                source_id=source.id,
                title=title[:1000],
                url=normalized_url,
                summary=summary,
                published_at=published_at,
            )

            session.add(article)
            saved_count += 1

        session.commit()

        print(f"Retrieved: {retrieved_count}")
        print(f"Saved: {saved_count}")
        print(f"Duplicates: {duplicate_count}")
        print(f"Filtered: {filtered_count}")
        print("Status: SUCCESS")

    except Exception as error:
        session.rollback()

        print("Status: ERROR")
        print(f"Error: {error}")

    return {
        "retrieved": retrieved_count,
        "saved": saved_count,
        "duplicates": duplicate_count,
        "filtered": filtered_count,
    }


def collect_news(k=LOOKBACK_DAYS):
    """Collect energy news published within the last k days."""

    if not isinstance(k, (int, float)) or isinstance(k, bool) or k <= 0:
        raise ValueError("k must be a positive number.")

    totals = {
        "retrieved": 0,
        "saved": 0,
        "duplicates": 0,
        "filtered": 0,
    }

    with SessionLocal() as session:
        sources = session.scalars(
            select(Source).where(Source.active.is_(True))
        ).all()

        print(f"ACTIVE SOURCES: {len(sources)}")
        print(f"LOOKBACK PERIOD: {k} days")

        with httpx.Client(
            headers=HEADERS,
            timeout=20.0,
            follow_redirects=True,
        ) as client:

            for source in sources:
                result = collect_source(
                    client,
                    source,
                    session,
                    k,
                )

                for key in totals:
                    totals[key] += result[key]

    print("\n========== COLLECTION SUMMARY ==========")
    print(f"Total retrieved: {totals['retrieved']}")
    print(f"Total saved: {totals['saved']}")
    print(f"Total duplicates: {totals['duplicates']}")
    print(f"Total filtered: {totals['filtered']}")

    return totals


if __name__ == "__main__":
    collect_news()
