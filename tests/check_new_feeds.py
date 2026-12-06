
import feedparser
import httpx

FEEDS = {
    "European Commission - Energy": (
        "https://energy.ec.europa.eu/node/2/rss_en"
    ),
    "ENTSO-E": (
        "https://transparency.entsoe.eu/news/rss"
    ),
}


for name, url in FEEDS.items():
    print(f"\nSOURCE: {name}")

    try:
        response = httpx.get(
            url,
            timeout=30,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0"},
        )

        print(f"HTTP STATUS: {response.status_code}")
        response.raise_for_status()

        feed = feedparser.parse(response.text)

        print(f"ENTRIES FOUND: {len(feed.entries)}")
        print(f"FEED ERROR: {feed.bozo}")

        for entry in feed.entries[:3]:
            print(f"- {entry.get('title', 'NO TITLE')}")
            print(f"  {entry.get('link', 'NO LINK')}")

    except Exception as error:
        print(f"ERROR: {error}")
