#!/usr/bin/env python3
"""Render the South Whidbey Sunrise RSS feed from tools/feed-data.json.

Usage: python3 tools/build_feed.py [output_path]
Default output: feed-draft.xml in the project root. On migration day the
same script renders the live feed.xml — the data file is the only input,
so production (Phase 4 of the migration checklist) appends one episode
entry per edition and re-renders.
"""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
PODCAST = "https://github.com/Podcastindex-org/podcast-namespace/blob/main/docs/1.0.md"
CONTENT = "http://purl.org/rss/1.0/modules/content/"
ATOM = "http://www.w3.org/2005/Atom"
for prefix, uri in [("itunes", ITUNES), ("podcast", PODCAST),
                    ("content", CONTENT), ("atom", ATOM)]:
    ET.register_namespace(prefix, uri)


def q(ns, tag):
    return f"{{{ns}}}{tag}"


def sub(parent, ns, tag, text=None, **attrib):
    el = ET.SubElement(parent, q(ns, tag) if ns else tag, attrib)
    if text is not None:
        el.text = text
    return el


def build(data):
    rss = ET.Element("rss", {"version": "2.0"})
    ch = ET.SubElement(rss, "channel")

    sub(ch, ATOM, "link", href=data["feed_url"], rel="self",
        type="application/rss+xml")
    sub(ch, None, "title", data["title"])
    sub(ch, None, "link", data["site_url"])
    sub(ch, None, "language", data["language"])
    sub(ch, None, "copyright", data["copyright"])
    sub(ch, None, "description", data["description"])
    sub(ch, ITUNES, "subtitle", data["subtitle"])
    sub(ch, ITUNES, "author", data["author"])
    sub(ch, ITUNES, "summary", data["description"])
    sub(ch, PODCAST, "guid", data["podcast_guid"])
    sub(ch, ITUNES, "type", "episodic")
    sub(ch, PODCAST, "locked", "no")
    owner = sub(ch, ITUNES, "owner")
    sub(owner, ITUNES, "name", data["owner_name"])
    sub(owner, ITUNES, "email", data["owner_email"])
    sub(ch, ITUNES, "image", href=data["media_base"] + data["cover_file"])
    for cat in data["categories"]:
        cel = sub(ch, ITUNES, "category", text=cat["text"])
        for s in cat.get("sub", []):
            sub(cel, ITUNES, "category", text=s)
    sub(ch, ITUNES, "explicit", "false")
    sub(ch, ITUNES, "new-feed-url", data["feed_url"])

    for ep in data["episodes"]:
        it = ET.SubElement(ch, "item")
        sub(it, None, "title", ep["title"])
        sub(it, ITUNES, "title", ep["title"])
        sub(it, ITUNES, "author", data["author"])
        sub(it, None, "description", ep["description"])
        ET.SubElement(it, "enclosure", {
            "url": data["media_base"] + ep["file"],
            "length": str(ep["length"]),
            "type": "audio/mpeg",
        })
        sub(it, None, "guid", ep["guid"], isPermaLink="false")
        sub(it, None, "pubDate", ep["pubDate"])
        sub(it, ITUNES, "duration", str(ep["duration"]))
        sub(it, ITUNES, "episode", str(ep["episode"]))
        sub(it, ITUNES, "episodeType", "full")
        sub(it, ITUNES, "explicit", "false")
        sub(it, PODCAST, "transcript",
            url=f"{data['site_url']}episodes/{ep['date']}/transcript.vtt",
            type="text/vtt")

    return ET.ElementTree(rss)


def main():
    data = json.loads((HERE / "feed-data.json").read_text())
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else PROJECT / "feed-draft.xml"
    tree = build(data)
    ET.indent(tree, space="  ")
    tree.write(out, encoding="utf-8", xml_declaration=True)
    print(f"wrote {out} ({out.stat().st_size} bytes, "
          f"{len(data['episodes'])} episodes)")


if __name__ == "__main__":
    main()
