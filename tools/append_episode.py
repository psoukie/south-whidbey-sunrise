#!/usr/bin/env python3
"""Append ONE episode entry to tools/feed-data.json, derived from its MP3.

This is the only sanctioned way to add an episode to the feed data
(Phase 4 of the Sunrise hosting migration, design settled Dec 5, 2026).
The production job hands this script the finished MP3; everything else
is derived or guarded here, in the mechanism — never free-handed:

- title, episode number, date and description come from the MP3's own
  ID3 tags (TIT2, TRCK, TDRC, COMM) — the same tags the pipeline embedded;
- length is the file's byte size; duration is ffprobe's, whole seconds;
- the GUID is minted here, once; pubDate is stamped here, now (UTC);
- the script REFUSES if the episode number, file name, or date already
  has an entry — a re-run can never double-append;
- before writing, it verifies every pre-existing entry is unchanged and
  the file grows by exactly one entry;
- the previous data file is kept as a dated backup, and the write is a
  temp file swapped in atomically.

Usage:
    python3 tools/append_episode.py EPISODE.mp3 [--data PATH]
                                    [--feed-out PATH] [--dry-run]

--data defaults to the feed-data.json next to this script. --feed-out
also renders the RSS feed (via build_feed.py) to the given path after a
successful append. Exit codes: 0 appended, 2 refused (duplicate or
missing tags), 1 other error.
"""

import argparse
import copy
import email.utils
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "pylib"))

from mutagen.id3 import ID3  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def refuse(msg):
    print(f"append_episode: REFUSED — {msg}", file=sys.stderr)
    sys.exit(2)


def probe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        capture_output=True, text=True)
    if out.returncode != 0:
        print(f"append_episode: ffprobe failed: {out.stderr.strip()}",
              file=sys.stderr)
        sys.exit(1)
    return int(float(out.stdout.strip()))


def derive_entry(mp3_path):
    """Build the feed-data entry from the MP3 alone."""
    try:
        tags = ID3(mp3_path)
    except Exception as exc:
        refuse(f"no readable ID3 tags in {mp3_path} ({exc})")

    def text_of(frame_id):
        frame = tags.get(frame_id)
        return str(frame).strip() if frame is not None else ""

    title = text_of("TIT2")
    track = text_of("TRCK")
    date = text_of("TDRC")[:10]
    comms = tags.getall("COMM")
    description = str(comms[0]).strip() if comms else ""

    missing = [name for name, val in
               [("TIT2 title", title), ("TRCK episode number", track),
                ("TDRC date", date), ("COMM description", description)]
               if not val]
    if missing:
        refuse("missing ID3 tag(s): " + ", ".join(missing))
    try:
        episode = int(track.split("/")[0])
    except ValueError:
        refuse(f"TRCK is not a number: {track!r}")

    return {
        "date": date,
        "title": title,
        "guid": str(uuid.uuid4()),
        "pubDate": email.utils.format_datetime(datetime.now(timezone.utc)),
        "description": description,
        "file": os.path.basename(mp3_path),
        "length": os.path.getsize(mp3_path),
        "duration": probe_duration(mp3_path),
        "episode": episode,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mp3", help="the finished episode MP3")
    ap.add_argument("--data", default=os.path.join(HERE, "feed-data.json"),
                    help="feed-data.json to append to (default: alongside "
                         "this script)")
    ap.add_argument("--feed-out", metavar="PATH",
                    help="also render the RSS feed to PATH after appending")
    ap.add_argument("--dry-run", action="store_true",
                    help="derive and check, but write nothing")
    args = ap.parse_args()

    if not os.path.isfile(args.mp3):
        print(f"append_episode: no such file: {args.mp3}", file=sys.stderr)
        return 1

    with open(args.data, encoding="utf-8") as fh:
        data = json.load(fh)
    before = copy.deepcopy(data["episodes"])

    entry = derive_entry(args.mp3)

    for old in before:
        if old["episode"] == entry["episode"]:
            refuse(f"episode {entry['episode']} already has an entry "
                   f"({old['date']}, guid {old['guid']})")
        if old["file"] == entry["file"]:
            refuse(f"file {entry['file']} already has an entry "
                   f"(episode {old['episode']})")
        if old["date"] == entry["date"]:
            refuse(f"date {entry['date']} already has an entry "
                   f"(episode {old['episode']})")

    print(json.dumps(entry, indent=2, ensure_ascii=False))
    if args.dry_run:
        print("append_episode: dry run — nothing written.")
        return 0

    data["episodes"] = [entry] + data["episodes"]

    # Integrity gate: every pre-existing entry must survive verbatim,
    # and the list must have grown by exactly one.
    after = data["episodes"]
    if len(after) != len(before) + 1 or after[1:] != before:
        print("append_episode: integrity check failed — existing entries "
              "changed; nothing written.", file=sys.stderr)
        return 1

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = os.path.join(os.path.dirname(args.data),
                              "feed-data-backups")
    os.makedirs(backup_dir, exist_ok=True)
    backup = os.path.join(
        backup_dir,
        f"{os.path.splitext(os.path.basename(args.data))[0]}-{stamp}.json")
    shutil.copy2(args.data, backup)

    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(args.data),
                               prefix=".feed-data-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, args.data)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise

    print(f"append_episode: episode {entry['episode']} appended "
          f"({entry['date']}); {len(after)} entries total; "
          f"backup at {backup}")

    if args.feed_out:
        sys.path.insert(0, HERE)
        import build_feed
        tree = build_feed.build(data)
        tree.write(args.feed_out, encoding="utf-8", xml_declaration=True)
        print(f"append_episode: feed rendered to {args.feed_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
