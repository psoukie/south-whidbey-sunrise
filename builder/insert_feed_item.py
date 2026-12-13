#!/usr/bin/env python3
"""Insert one VM-rendered RSS item into the existing Sunrise feed.

Usage:
    python3 builder/insert_feed_item.py <rss-item.xml> <episode.json> [feed.xml]

Publication freezes an episode.  feed.xml is the published record, not
a build artifact: this script makes one textual insertion before the
first existing item, leaving the channel header and every published
item byte-for-byte untouched.  It never renders a description and
never parses-and-reserializes the feed.  The new fragment is checked
against its manifest, duplicate GUID/date/episode are refused, and the
result is parsed once only to prove it is well-formed XML before the
file is replaced.
"""

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
PODCAST = "https://podcastindex.org/namespace/1.0"
ITEM_START = b"    <item>\n"


def refuse(message):
    raise SystemExit(f"insert_feed_item: REFUSED — {message}")


def checked_item(item_bytes, manifest):
    try:
        item = item_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        refuse(f"rss-item.xml is not UTF-8: {exc}")
    if not item.startswith("    <item>\n") or not item.endswith("    </item>\n"):
        refuse("rss-item.xml is not one feed-indented, newline-terminated item")
    if item.count("    <item>\n") != 1 or item.count("    </item>\n") != 1:
        refuse("rss-item.xml must contain exactly one item")
    wrapper = (
        f'<rss xmlns:itunes="{ITUNES}" xmlns:podcast="{PODCAST}">'
        f"<channel>{item}</channel></rss>")
    try:
        root = ET.fromstring(wrapper)
    except ET.ParseError as exc:
        refuse(f"rss-item.xml is not well-formed XML: {exc}")
    items = root.findall("./channel/item")
    if len(items) != 1:
        refuse("rss-item.xml must contain exactly one item")
    element = items[0]
    guid = element.findtext("guid")
    episode = element.findtext(f"{{{ITUNES}}}episode")
    transcript = element.find(f"{{{PODCAST}}}transcript")
    transcript_url = transcript.get("url", "") if transcript is not None else ""
    if guid != manifest.get("guid"):
        refuse("rss-item.xml GUID does not match episode.json")
    if episode != str(manifest.get("episode")):
        refuse("rss-item.xml episode does not match episode.json")
    if f"/episodes/{manifest.get('date')}/transcript.vtt" not in transcript_url:
        refuse("rss-item.xml transcript date does not match episode.json")
    if not manifest.get("chapters"):
        refuse("episode.json has no chapters; publication blocked")
    return item


def main(argv):
    if len(argv) not in (3, 4):
        raise SystemExit(__doc__)
    item_path = Path(argv[1])
    manifest_path = Path(argv[2])
    feed_path = Path(argv[3]) if len(argv) == 4 else Path("feed.xml")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    item = checked_item(item_path.read_bytes(), manifest)
    feed = feed_path.read_bytes()
    try:
        feed_text = feed.decode("utf-8")
    except UnicodeDecodeError as exc:
        refuse(f"{feed_path} is not UTF-8: {exc}")

    if manifest["guid"] in feed_text:
        refuse(f"GUID {manifest['guid']} is already in {feed_path}")
    if re.search(rf"<itunes:episode>{int(manifest['episode'])}"
                 r"</itunes:episode>", feed_text):
        refuse(f"episode {manifest['episode']} is already in {feed_path}")
    if f"/episodes/{manifest['date']}/transcript.vtt" in feed_text:
        refuse(f"date {manifest['date']} is already in {feed_path}")

    at = feed.find(ITEM_START)
    if at < 0:
        at = feed.find(b"  </channel>")
        if at < 0:
            refuse(f"no item or channel close found in {feed_path}")
    updated = feed[:at] + item.encode("utf-8") + feed[at:]
    try:
        ET.fromstring(updated)
    except ET.ParseError as exc:
        refuse(f"resulting feed is not well-formed XML: {exc}")
    feed_path.write_bytes(updated)
    print(f"inserted episode {manifest['episode']} ({manifest['date']}) "
          f"into {feed_path}; published items untouched")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
