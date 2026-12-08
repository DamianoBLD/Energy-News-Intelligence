"""Check that every feed in config/sources.yaml answers and parses.

Useful before activating a new source:

    python tools/check_feeds.py
"""

from pathlib import Path

import feedparser
import httpx
import yaml


CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "sources.yaml"

HEADERS = {
    "User-Agent": "CommodityMarketIntelligence/0.1 (RSS reader)"
}


def check_feed(client, source):
    name = source["name"]
    url = source["feed_url"]

    print(f"\n{'=' * 65}")
    print(f"SOURCE: {name}")
    print(f"URL: {url}")

    try:
        response = client.get(url)
        print(f"HTTP STATUS: {response.status_code}")
        print(f"CONTENT TYPE: {response.headers.get('content-type', 'unknown')}")

        response.raise_for_status()

        parsed = feedparser.parse(response.content)

        print(f"FEED TITLE: {parsed.feed.get('title', 'Not available')}")
        print(f"FEED VERSION: {parsed.version or 'Unknown'}")
        print(f"ENTRIES FOUND: {len(parsed.entries)}")
        print(f"PARSE WARNING: {parsed.bozo}")

        if parsed.bozo:
            print(f"PARSE ERROR: {parsed.bozo_exception}")

        if parsed.entries:
            print("\nFIRST 3 ARTICLES:")

            for entry in parsed.entries[:3]:
                print(f"- TITLE: {entry.get('title', 'No title')}")
                print(f"  LINK: {entry.get('link', 'No link')}")
                print(
                    f"  DATE: "
                    f"{entry.get('published', entry.get('updated', 'No date'))}"
                )

        valid = (
            response.status_code == 200
            and bool(parsed.version)
            and len(parsed.entries) > 0
            and not parsed.bozo
        )

        print(f"\nRESULT: {'PASS' if valid else 'CHECK REQUIRED'}")

    except httpx.HTTPStatusError as error:
        print(f"HTTP ERROR: {error.response.status_code}")

    except httpx.RequestError as error:
        print(f"CONNECTION ERROR: {error}")

    except Exception as error:
        print(f"UNEXPECTED ERROR: {error}")


def main():
    with CONFIG_PATH.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    sources = config.get("sources", [])

    print(f"FEEDS TO CHECK: {len(sources)}")

    with httpx.Client(
        headers=HEADERS,
        timeout=20.0,
        follow_redirects=True,
    ) as client:

        for source in sources:
            status = "ACTIVE" if source.get("active", True) else "INACTIVE"
            print(f"\nCONFIGURATION STATUS: {status}")
            check_feed(client, source)


if __name__ == "__main__":
    main()
