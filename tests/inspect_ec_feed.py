
import feedparser
from datetime import datetime

URL = "https://energy.ec.europa.eu/node/2/rss_en"

feed = feedparser.parse(URL)

print(f"TOTAL ARTICLES: {len(feed.entries)}")

for entry in feed.entries[:15]:
    print("\nTITLE:", entry.get("title"))
    print("PUBLISHED:", entry.get("published"))
    print("SUMMARY:", entry.get("summary", "")[:300])
    print("LINK:", entry.get("link"))
