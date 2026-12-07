#!/usr/bin/env python3
"""Build the South Whidbey Sunrise website from real episode data.

Renders the static site into <project>/site-build/ from:
  tools/feed-data.json          episode metadata (title, date, description,
                                duration, enclosure file, episode number)
  episodes/<date>/turns/*.txt   the spoken text, one file per turn
  episodes/<date>/chapters.txt  chapter starts (episodes 4-8)
  episodes/<date>/segments.txt  chapter -> starting turn (episodes 4-8)

Design templates are Sol's approved prototype (GitHub branch
prototype-crossing, commit 9bcbc0e): markup structure and styles.css are
reused; the CSS below is Sol's file verbatim plus a small appended block.

Data notes — episodes 1-3 (2026-11-25, 2026-11-26, 2026-11-27) predate
chapters.txt/segments.txt, and their feed descriptions carry no chapter
block. Their chapter structure is reconstructed from script.md's section
layout mapped onto the turns, using the canonical chapter names of the
later episodes (the Almanac folds into Closing, as in episodes 4-8).
Timings: episodes 1-2 from the build concat lists (intro + processed
turns + spacers; the sums reconcile with the finished MP3 durations to
<0.01 s); episode 3 from silence detection on the finished MP3 (the ten
inter-turn gaps sit at a constant ~6.5 s offset from the body timeline,
confirming the assignment; the outro side of episode 3's build does not
reconcile by concat arithmetic, so the measured gaps are used).

Usage: python3 tools/build_site.py
"""

import json
import os
import re
import subprocess
import sys
from datetime import date as date_cls
from html import escape

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJECT, "site-build")
EP_ROOT = os.path.join(PROJECT, "episodes")

APPLE = "https://podcasts.apple.com/us/podcast/south-whidbey-sunrise/id6839390891"
SPOTIFY = "https://open.spotify.com/show/2NDxscDAvsZ0L2NNaIwzkB"
AMAZON = "https://music.amazon.com/podcasts/58d64354-d76d-48ee-adb2-8b4102a3e04a/south-whidbey-sunrise"
RSS = "https://southwhidbeysunrise.com/feed.xml"
ABOUT_TEXT = (
    "South Whidbey Sunrise is a weekday morning newscast with the day's "
    "essential briefing in under ten minutes, focused on the south end of "
    "Whidbey Island, Washington."
)

WARNINGS = []


def warn(msg):
    WARNINGS.append(msg)
    print(f"WARNING: {msg}", file=sys.stderr)


# ---------------------------------------------------------------- data

def media_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"ffprobe failed on {path}: {out.stderr.strip()}")
    return float(out.stdout.strip())


def clean_paragraphs(text):
    """Split turn text into spoken paragraphs, dropping the break-sandwich
    stitching lines ('---' and '...') that the script format carries."""
    lines = [ln for ln in text.split("\n") if ln.strip() not in ("---", "...")]
    paras = []
    for chunk in re.split(r"\n\s*\n", "\n".join(lines)):
        para = " ".join(ln.strip() for ln in chunk.split("\n")).strip()
        if para:
            paras.append(para)
    return paras


def turn_paragraphs(ep_date, turn_no):
    path = os.path.join(EP_ROOT, ep_date, "turns", f"turn-{turn_no:02d}.txt")
    with open(path, encoding="utf-8") as fh:
        return clean_paragraphs(fh.read())


def turn_numbers(ep_date):
    folder = os.path.join(EP_ROOT, ep_date, "turns")
    nums = []
    for name in os.listdir(folder):
        m = re.fullmatch(r"turn-(\d+)\.txt", name)
        if m:
            nums.append(int(m.group(1)))
    return sorted(nums)


def chapters_from_files(ep):
    """Episodes 4-8: chapters.txt + segments.txt are authoritative."""
    d = ep["date"]
    folder = os.path.join(EP_ROOT, d)
    chap_lines = []
    with open(os.path.join(folder, "chapters.txt"), encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                m = re.fullmatch(r"(\d+):(\d+):(\d+) (.+)", line)
                chap_lines.append((int(m.group(1)) * 3600 + int(m.group(2)) * 60
                                   + int(m.group(3)), m.group(4)))
    segs = []
    with open(os.path.join(folder, "segments.txt"), encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                m = re.fullmatch(r"turn-(\d+) (.+)", line)
                segs.append((int(m.group(1)), m.group(2)))
    if [n for _, n in segs] != [n for _, n in chap_lines]:
        warn(f"{d}: segments.txt chapter names differ from chapters.txt")
    all_turns = turn_numbers(d)
    chapters = []
    for i, (start_turn, name) in enumerate(segs):
        end_turn = segs[i + 1][0] - 1 if i + 1 < len(segs) else max(all_turns)
        paras = []
        for t in range(start_turn, end_turn + 1):
            paras.extend(turn_paragraphs(d, t))
        chapters.append({"name": name, "start": float(chap_lines[i][0]),
                         "paragraphs": paras})
    return chapters


# Chapter groupings for episodes 1-3, reconstructed from script.md's
# sections mapped 1:1 onto turns (verified against the turn texts).
RECONSTRUCTED_GROUPS = {
    "2026-11-25": [("Top Story", [1]), ("Weather", [2]),
                   ("News", [3, 4, 5]), ("Travel", [6]),
                   ("Science and Technology", [7]), ("Closing", [8, 9])],
    "2026-11-26": [("Top Story", [1]), ("Weather", [2]),
                   ("News", [3, 4, 5, 6]), ("Travel", [7]),
                   ("Arts and Entertainment", [8]), ("Closing", [9, 10])],
    "2026-11-27": [("Top Story", [1]), ("Weather", [2]),
                   ("News", [3, 4, 5, 6, 7]), ("Travel", [8]),
                   ("The Whidbey Weekend", [9]), ("Closing", [10, 11])],
}


def concat_turn_starts(ep_date, concat_rel, with_intro):
    """Turn start times from a build concat list (file '...' lines)."""
    folder = os.path.join(EP_ROOT, ep_date)
    with open(os.path.join(folder, concat_rel), encoding="utf-8") as fh:
        files = re.findall(r"file '([^']+)'", fh.read())
    starts = {}
    t = 0.0
    for path in files:
        base = os.path.basename(path)
        m = re.fullmatch(r"turn-(\d+)\.mp3", base)
        if m:
            starts[int(m.group(1))] = t
        t += media_duration(path)
    if with_intro:
        intro = media_duration(os.path.join(PROJECT, "assets", "jingle-intro.mp3"))
        outro = media_duration(os.path.join(PROJECT, "assets", "jingle-outro.mp3"))
        starts = {k: v + intro for k, v in starts.items()}
        total = t + intro + outro
    else:
        total = t
    final = media_duration(os.path.join(
        folder, f"south-whidbey-sunrise-{ep_date}.mp3"))
    if abs(total - final) > 0.5:
        warn(f"{ep_date}: concat reconstruction total {total:.2f}s differs "
             f"from final MP3 {final:.2f}s")
    return starts


def detected_turn_starts(ep_date):
    """Turn start times from silence gaps in the finished MP3 (episode 3)."""
    folder = os.path.join(EP_ROOT, ep_date)
    mp3 = os.path.join(folder, f"south-whidbey-sunrise-{ep_date}.mp3")
    proc = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", mp3, "-af",
         "silencedetect=noise=-55dB:d=0.5", "-f", "null", "-"],
        capture_output=True, text=True)
    starts_at = [float(x) for x in
                 re.findall(r"silence_start: ([\d.]+)", proc.stderr)]
    durs = [float(x) for x in
            re.findall(r"silence_duration: ([\d.]+)", proc.stderr)]
    gaps = [(s, s + dur) for s, dur in zip(starts_at, durs)]
    n = len(turn_numbers(ep_date))
    final = media_duration(mp3)
    if len(gaps) != n:
        warn(f"{ep_date}: expected {n} silence gaps, found {len(gaps)}")
    if gaps and abs(gaps[-1][1] - final) > 0.5:
        warn(f"{ep_date}: last silence gap does not end at the file end")
    # gaps[0..n-2] are the inter-turn spacers; gaps[n-1] is the outro fade.
    return {k: gaps[k - 2][1] for k in range(2, n + 1)}


def chapters_reconstructed(ep):
    d = ep["date"]
    if d == "2026-11-25":
        starts = concat_turn_starts(d, "turns/concat.txt", with_intro=False)
    elif d == "2026-11-26":
        starts = concat_turn_starts(d, "turns/concat-build.txt", with_intro=True)
    else:
        starts = detected_turn_starts(d)
    chapters = []
    for name, turns in RECONSTRUCTED_GROUPS[d]:
        paras = []
        for t in turns:
            paras.extend(turn_paragraphs(d, t))
        start = 0.0 if turns[0] == 1 else float(starts[turns[0]])
        chapters.append({"name": name, "start": start, "paragraphs": paras})
    return chapters


def load_episodes():
    with open(os.path.join(PROJECT, "tools", "feed-data.json"),
              encoding="utf-8") as fh:
        data = json.load(fh)
    media_base = data["media_base"]
    episodes = []
    for ep in data["episodes"]:
        d = ep["date"]
        if os.path.exists(os.path.join(EP_ROOT, d, "chapters.txt")):
            chapters = chapters_from_files(ep)
        else:
            chapters = chapters_reconstructed(ep)
        ep = dict(ep)
        ep["chapters"] = chapters
        ep["audio_url"] = media_base + ep["file"]
        episodes.append(ep)
    episodes.sort(key=lambda e: e["date"], reverse=True)  # newest first
    return episodes


# ------------------------------------------------------- description bits

CHAPTER_LINE = re.compile(r"^\d{2}:\d{2}:\d{2} ")


def description_paragraphs(desc):
    """The full feed description as paragraphs: the credits block, then
    each segment line as its own paragraph. The trailing chapter block is
    omitted here — it is rendered as the chapter rail."""
    paras = []
    for block in desc.split("\n\n"):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if lines and all(CHAPTER_LINE.match(ln) for ln in lines):
            continue
        paras.extend(lines)
    return paras


def description_first_content_line(desc):
    blocks = desc.split("\n\n")
    for block in blocks[1:]:
        for ln in block.split("\n"):
            if ln.strip() and not CHAPTER_LINE.match(ln.strip()):
                return ln.strip()
    return ""


def description_segment_line(desc, prefix):
    for ln in desc.split("\n"):
        if ln.startswith(prefix):
            return ln[len(prefix):].strip()
    return None


# ------------------------------------------------------------- formatting

def esc(text):
    return escape(str(text), quote=True)


def esc_text(text):
    """Escape for HTML text nodes (quotes may stay literal)."""
    return escape(str(text), quote=False)


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def long_date(iso):
    return date_cls.fromisoformat(iso).strftime("%A, %B %-d, %Y")


def hms(seconds):
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def vtt_ts(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def mmss(seconds):
    s = int(seconds)
    return f"{s // 60:02d}:{s % 60:02d}"


def iso_dur(seconds):
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    parts = ""
    if h:
        parts += f"{h}H"
    if m:
        parts += f"{m}M"
    if sec or not parts:
        parts += f"{sec}S"
    return "PT" + parts


def runtime_text(duration):
    return f"{round(duration / 60)} min"


def meta_line(ep):
    return (f'<p class="meta"><time datetime="{ep["date"]}">'
            f'{long_date(ep["date"])}</time>'
            f'<time datetime="{iso_dur(ep["duration"])}">'
            f'{runtime_text(ep["duration"])}</time></p>')


# --------------------------------------------------------------- templates

PROTO_CSS = r""":root {
  --paper: #F7FAFC;
  --navy: #13305B;
  --mist: #E8F2FB;
  --water: #9AD0FD;
  --gold: #FEC83E;
  --rule: color-mix(in srgb, var(--navy) 24%, var(--paper));
  --serif: Georgia, "Times New Roman", serif;
  --sans: system-ui, sans-serif;
}

* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--navy);
  font: 1rem/1.6 var(--sans);
}
a { color: inherit; text-underline-offset: 0.21em; }
a:hover { text-decoration-thickness: 0.14em; }
:focus-visible { outline: 2px solid var(--navy); outline-offset: 4px; }
[id] { scroll-margin-block-start: 1rem; }
h1, h2, h3 { margin: 0; font-family: var(--serif); line-height: 1.12; }
h1 { max-inline-size: 22ch; font-size: clamp(2.25rem, 6vw, 4.75rem); text-wrap: balance; }
h2 { font-size: clamp(1.65rem, 3vw, 2.2rem); }
h3 { font-size: 1.28rem; }
p { margin: 0; }
p + p { margin-block-start: 0.85rem; }
time { font-variant-numeric: tabular-nums; }

.wrap { inline-size: min(100% - 2rem, 68rem); margin-inline: auto; }
.skip-link {
  position: absolute;
  z-index: 1;
  inset: 0 auto auto 1rem;
  padding: 0.5rem 1rem;
  background: var(--gold);
  transform: translateY(-150%);
}
.skip-link:focus { transform: translateY(0.5rem); }
.masthead { color: var(--paper); background: var(--navy); }
.masthead-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  column-gap: 0.75rem;
  padding-block: 0.65rem;
  border-block-end: 2px solid var(--gold);
}
.masthead :focus-visible { outline-color: var(--gold); }
.brand { flex: none; display: block; }
.brand img { display: block; inline-size: clamp(4rem, 11vw, 6rem); block-size: auto; }
.site-nav ul, .link-list {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.1rem clamp(0.75rem, 2.5vw, 1.8rem);
  padding: 0;
  margin: 0;
  list-style: none;
}
.site-nav a, .link-list a, .actions a {
  display: inline-flex;
  align-items: center;
  min-block-size: 44px;
}
.site-nav a { text-decoration: none; font-weight: 600; font-size: 0.875rem; }
.site-nav a:hover, .site-nav a[aria-current] {
  text-decoration: underline;
  text-decoration-color: var(--gold);
  text-decoration-thickness: 2px;
}

.lead { padding-block: clamp(2rem, 6vw, 4.5rem) 2rem; }
.kicker, .meta, .sample-note { font-size: 0.875rem; }
.kicker { font-weight: 750; letter-spacing: 0.09em; text-transform: uppercase; }
.meta { display: flex; flex-wrap: wrap; gap: 0.15rem 0.6rem; margin-block: 0.45rem 0.85rem; }
.meta time + time::before { content: "·"; margin-inline-end: 0.6rem; }
.summary { max-inline-size: 64ch; margin-block-start: 1rem; font-size: clamp(1rem, 2vw, 1.2rem); }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: 0.35rem 1.3rem; margin-block-start: 1.25rem; }
.button { padding: 0.45rem 0.95rem; background: var(--navy); color: var(--paper); font-weight: 650; }
.sample-note { margin-block-start: 0.7rem; max-inline-size: 65ch; }

.conditions {
  padding: clamp(1rem, 3vw, 1.65rem);
  border-block-start: 4px solid var(--water);
  background: var(--mist);
}
.conditions > p { margin-block-start: 0.35rem; font-size: 0.875rem; }
.conditions dl {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 11rem), 1fr));
  gap: 1rem;
  margin: 1.1rem 0 0;
}
.conditions dl > div { border-block-start: 1px solid var(--rule); padding-block-start: 0.45rem; }
.conditions dt { font-weight: 700; }
.conditions dd { margin: 0.1rem 0 0; }

.home-sections { display: grid; gap: 2rem; padding-block: 2.5rem 3.5rem; }
.edition-list { padding: 0; margin: 0.85rem 0 0; list-style: none; border-block-end: 1px solid var(--rule); }
.edition-list > li { border-block-start: 1px solid var(--rule); }
.edition-list summary { padding-block: 0.7rem; cursor: pointer; }
.edition-list summary::marker { font-size: 0.75em; }
.edition-list strong { font-family: var(--serif); font-size: 1.2rem; }
.edition-list .meta { margin-block: 0.25rem 0; }
.edition-list details > div { padding: 0 0 0.9rem 1rem; }
.compact-chapters { padding-inline-start: 1.3rem; }
.about p { margin-block-start: 0.7rem; }
.follow { margin-block-start: 1.5rem; }

.episode-head { border-block-end: 1px solid var(--rule); }
.episode-layout { display: grid; gap: 2rem; padding-block: 1.75rem 3.5rem; }
.chapter-nav { align-self: start; background: var(--mist); padding: 1rem; border-block-start: 3px solid var(--water); }
.chapter-nav ol { margin: 0.65rem 0 0; padding: 0; list-style: none; }
.chapter-nav a {
  display: flex;
  gap: 0.65rem;
  align-items: baseline;
  padding-block: 0.48rem;
  min-block-size: 44px;
  border-block-start: 1px solid var(--rule);
}
.chapter-nav time, .chapter-time { font-size: 0.875rem; font-weight: 600; }
.chapter-nav time { flex: none; }
.transcript { max-inline-size: 68ch; }
.transcript header { margin-block-end: 1.05rem; }
.transcript section { border-block-start: 1px solid var(--rule); padding-block: 1.05rem; }
.transcript section:target { border-block-start: 3px solid var(--navy); }
.transcript h3 { margin-block: 0.3rem 0.5rem; }
.footer { padding-block: 1rem; border-block-start: 1px solid var(--rule); font-size: 0.875rem; }

@media (min-width: 48rem) {
  .wrap { inline-size: min(100% - 4rem, 68rem); }
  .home-sections { grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr); gap: 3rem; }
  .about { border-inline-start: 1px solid var(--rule); padding-inline-start: 1.5rem; }
  .episode-layout { grid-template-columns: minmax(13rem, 1fr) minmax(0, 2.6fr); gap: clamp(2rem, 5vw, 4rem); }
}"""

APPEND_CSS = """
/* Build-out additions: audio player, episode description measure,
   archive spacing, previous/next navigation. */
audio { display: block; inline-size: 100%; margin-block-start: 1.25rem; }
.ep-desc { max-inline-size: 68ch; }
.archive-list { margin-block-end: 3.5rem; }
.episode-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1.5rem;
  justify-content: space-between;
  padding-block-end: 2.5rem;
}
.episode-nav a { display: inline-flex; align-items: center; min-block-size: 44px; }

/* Site tweaks (Dec 5, 2026): one content measure on home and archive,
   and a hidden sticky mini bar the masthead uncovers on scroll. */

/* Tweak (Dec 6, 2026): a thin, quiet scrollbar with its gutter always
   reserved. The archive page is short enough not to scroll on a desktop
   monitor while the home and episode pages always do; without a
   reserved gutter, the wrap column changes width and position between
   them. The bar itself is restyled thin in the site palette — Pavel's
   pick over a JavaScript overlay bar, which the site's zero-JS design
   rules out. Standard properties for Firefox and Chrome; the webkit
   rules cover Safari and older Chrome. */
html {
  scrollbar-gutter: stable;
  scrollbar-width: thin;
  scrollbar-color: color-mix(in srgb, var(--navy) 38%, var(--paper)) transparent;
}
::-webkit-scrollbar { width: 8px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb {
  background: color-mix(in srgb, var(--navy) 38%, var(--paper));
  border-radius: 4px;
}
::-webkit-scrollbar-thumb:hover {
  background: color-mix(in srgb, var(--navy) 55%, var(--paper));
}

/* Tweak 1: at desktop widths the home page no longer splits into two
   columns, so the Recent episodes list takes the same full measure of
   the wrap as the archive list on /episodes/. About stacks below it,
   its divider moved from the side to the top. */
@media (min-width: 48rem) {
  .home-sections { grid-template-columns: minmax(0, 1fr); }
  .about {
    border-inline-start: none;
    border-block-start: 1px solid var(--rule);
    padding-inline-start: 0;
    padding-block-start: 1.5rem;
  }
}

/* Tweak 2 (rebuilt): hidden sticky mini bar. A compact bar (icon +
   nav) is sticky at the very top of the document but starts out
   fully covered by the opaque masthead, which is pulled up over it
   by the bar's negative bottom margin. The masthead itself is
   ordinary flow content — not sticky — so scrolling carries it away
   and uncovers the mini bar, already pinned. Pure CSS: no
   scroll-driven animations (WebKit on iPhone does not engage them)
   and no JavaScript. The mini bar is a visual duplicate of the
   masthead's branding and nav: it is aria-hidden and its links are
   removed from the tab order; the accessible nav is the main one.
   --mini-h is the bar's exact height at every viewport: the icon's
   width clamp times its aspect (80.6/127.5 = 0.6322), plus 0.4rem
   of breathing room above and below. */
:root { --mini-h: calc(clamp(4rem, 11vw, 6rem) * 0.6322 + 0.8rem); }
/* translateZ(0) promotes the masthead to its own compositing layer:
   WebKit paints a stuck sticky element on a promoted layer above a
   plain positioned sibling regardless of z-index, so without this
   the mini bar stayed on top of the masthead when scrolled back to
   the top. On the same plane, z-index 6 vs 5 resolves as intended. */
.masthead { position: relative; z-index: 6; transform: translateZ(0); background: var(--navy); }
.masthead-inner { padding-block: 0.9rem; }
.skip-link { z-index: 20; }
.brand .logo-full { inline-size: clamp(6.8rem, 18.7vw, 10.2rem); }
.mini-bar {
  position: sticky;
  top: 0;
  z-index: 5;
  block-size: var(--mini-h);
  margin-block-end: calc(-1 * var(--mini-h));
  background: var(--navy);
  color: var(--paper);
  border-block-end: 2px solid var(--gold);
  overflow: hidden;
}
.mini-bar :focus-visible { outline-color: var(--gold); }
.mini-bar-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  column-gap: 0.75rem;
  block-size: 100%;
}
.mini-brand { flex: none; display: block; }
.mini-brand img {
  display: block;
  inline-size: clamp(4rem, 11vw, 6rem);
  block-size: auto;
}
.mini-nav ul {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.1rem clamp(0.75rem, 2.5vw, 1.8rem);
  padding: 0;
  margin: 0;
  list-style: none;
}
.mini-nav a {
  display: inline-flex;
  align-items: center;
  min-block-size: 44px;
  text-decoration: none;
  font-weight: 600;
  font-size: 0.875rem;
}
/* Anchors land below the pinned mini bar, not under it. */
[id] { scroll-margin-block-start: calc(var(--mini-h) + 0.5rem); }
"""


def head(title, meta_desc):
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{esc(meta_desc)}">
  <title>{esc_text(title)}</title>
  <link rel="stylesheet" href="/styles.css">
  <link rel="icon" type="image/svg+xml" href="/south-whidbey-sunrise-logo-web.svg">
  <link rel="alternate" type="application/rss+xml" title="South Whidbey Sunrise" href="{RSS}">
</head>
"""


def masthead(current):
    def item(href, label, cur=None):
        attr = f' aria-current="{cur}"' if cur else ""
        return f'          <li><a href="{href}"{attr}>{label}</a></li>'

    def mini_item(href, label):
        return f'          <li><a href="{href}" tabindex="-1">{label}</a></li>'

    home_cur = "page" if current == "home" else None
    ep_cur = {"episodes": "page", "episode": "location"}.get(current)
    return f"""<body>
  <a class="skip-link" href="#main">Skip to content</a>
  <div class="mini-bar" aria-hidden="true">
    <div class="wrap mini-bar-inner">
      <a class="mini-brand" href="/" tabindex="-1"><img src="/south-whidbey-sunrise-logo-icon.svg" width="128" height="81" alt=""></a>
      <nav class="mini-nav">
        <ul>
{mini_item("/", "Home")}
{mini_item("/episodes/", "Episodes")}
{mini_item("/#about", "About")}
        </ul>
      </nav>
    </div>
  </div>
  <header class="masthead">
    <div class="wrap masthead-inner">
      <a class="brand" href="/"><img class="logo-full" src="/south-whidbey-sunrise-logo-web.svg" width="175" height="175" alt="South Whidbey Sunrise home"></a>
      <nav class="site-nav" aria-label="Main">
        <ul>
{item("/", "Home", home_cur)}
{item("/episodes/", "Episodes", ep_cur)}
          <!-- A future Events section can link to /events/ here. -->
{item("/#about", "About")}
        </ul>
      </nav>
    </div>
  </header>
"""


def listen_actions(ep, include_episode_link):
    links = [
        f'<a href="{APPLE}">Apple Podcasts</a>',
        f'<a href="{SPOTIFY}">Spotify</a>',
        f'<a href="{AMAZON}">Amazon Music</a>',
        f'<a href="{RSS}">RSS</a>',
    ]
    if include_episode_link:
        links.append(
            f'<a href="/episodes/{ep["date"]}/">Summary &amp; transcript</a>')
    return ('      <div class="actions">\n        '
            + "\n        ".join(links) + "\n      </div>")


def audio_element(ep):
    return (f'      <audio controls preload="none" src="{esc(ep["audio_url"])}">'
            f'<a href="{esc(ep["audio_url"])}">Download the episode audio (MP3)</a>'
            f'</audio>')


def edition_item(ep, strip_show_prefix=False):
    title = ep["title"]
    if strip_show_prefix and title.startswith("South Whidbey Sunrise — "):
        title = title[len("South Whidbey Sunrise — "):]
    chapters = "".join(
        f'\n                  <li><time datetime="{iso_dur(c["start"])}">'
        f'{mmss(c["start"])}</time> {esc_text(c["name"])}</li>'
        for c in ep["chapters"])
    return f"""          <li>
            <details>
              <summary>
                <strong>{esc_text(title)}</strong>
                <span class="meta"><time datetime="{ep["date"]}">{long_date(ep["date"])}</time><time datetime="{iso_dur(ep["duration"])}">{runtime_text(ep["duration"])}</time></span>
              </summary>
              <div>
                <p>{esc_text(description_first_content_line(ep["description"]))}</p>
                <ol class="compact-chapters" aria-label="Chapters">{chapters}
                </ol>
                <a href="/episodes/{ep["date"]}/">Episode &amp; transcript</a>
              </div>
            </details>
          </li>"""


def follow_block():
    return f"""        <nav class="follow" aria-labelledby="follow-title">
          <h3 id="follow-title">Listen &amp; follow</h3>
          <ul class="link-list" role="list">
            <li><a href="{APPLE}">Apple Podcasts</a></li>
            <li><a href="{SPOTIFY}">Spotify</a></li>
            <li><a href="{AMAZON}">Amazon Music</a></li>
            <li><a href="{RSS}">RSS</a></li>
          </ul>
        </nav>"""


# ------------------------------------------------------------------ pages

def render_home(episodes):
    latest = episodes[0]
    weather = description_segment_line(latest["description"], "Weather:")
    travel = description_segment_line(latest["description"], "Travel:")
    cond = ""
    if weather is not None:
        cond += f"""
        <div>
          <dt><a href="/episodes/{latest["date"]}/#weather">Weather</a></dt>
          <dd>{esc_text(weather)}</dd>
        </div>"""
    if travel is not None:
        cond += f"""
        <div>
          <dt><a href="/episodes/{latest["date"]}/#travel">Travel</a></dt>
          <dd>{esc_text(travel)}</dd>
        </div>"""
    if weather is None or travel is None:
        warn(f"home conditions panel: missing Weather/Travel line in "
             f"{latest['date']} description")
    recent = "\n".join(edition_item(ep, strip_show_prefix=True)
                       for ep in episodes[1:])
    return f"""{head("South Whidbey Sunrise", "South Whidbey Sunrise, a weekday morning newscast for the south end of Whidbey Island.")}
{masthead("home")}
  <main id="main" class="wrap" tabindex="-1">
    <article class="lead" aria-labelledby="latest-title">
      <p class="kicker">Latest edition &middot; Episode {latest["episode"]}</p>
      {meta_line(latest)}
      <h1 id="latest-title">{esc_text(latest["title"])}</h1>
      <p class="summary">{esc_text(description_first_content_line(latest["description"]))}</p>
{audio_element(latest)}
{listen_actions(latest, include_episode_link=True)}
    </article>

    <section class="conditions" aria-labelledby="conditions-title">
      <h2 id="conditions-title">Weather &amp; travel</h2>
      <p>Conditions from the <time datetime="{latest["date"]}">{long_date(latest["date"])}</time> briefing.</p>
      <dl>{cond}
      </dl>
    </section>

    <div class="home-sections">
      <section id="episodes" aria-labelledby="recent-title">
        <h2 id="recent-title">Recent episodes</h2>
        <ol class="edition-list" role="list">
{recent}
        </ol>
      </section>

      <section id="about" class="about" aria-labelledby="about-title">
        <h2 id="about-title">About the show</h2>
        <p>{esc_text(ABOUT_TEXT)}</p>
{follow_block()}
      </section>
    </div>
  </main>

  <footer class="footer"><div class="wrap">Langley &middot; Clinton &middot; Freeland &middot; Coupeville</div></footer>
</body>
</html>
"""


def render_archive(episodes):
    items = "\n".join(edition_item(ep) for ep in episodes)
    return f"""{head("Episodes | South Whidbey Sunrise", "Every episode of South Whidbey Sunrise, a weekday morning newscast for the south end of Whidbey Island.")}
{masthead("episodes")}
  <main id="main" class="wrap" tabindex="-1">
    <div class="lead">
      <p class="kicker">Archive</p>
      <h1 id="archive-title">Episodes</h1>
    </div>
    <ol class="edition-list archive-list" role="list">
{items}
    </ol>
  </main>

  <footer class="footer"><div class="wrap">Langley &middot; Clinton &middot; Freeland &middot; Coupeville</div></footer>
</body>
</html>
"""


def render_episode_page(ep, newer, older):
    desc_paras = "\n        ".join(
        f'<p class="ep-desc">{esc_text(p)}</p>'
        for p in description_paragraphs(ep["description"]))
    rail = ""
    sections = ""
    for c in ep["chapters"]:
        slug = slugify(c["name"])
        rail += (f'\n            <li><a href="#{slug}">'
                 f'<time datetime="{iso_dur(c["start"])}">{mmss(c["start"])}</time> '
                 f'{esc_text(c["name"])}</a></li>')
        paras = "\n            ".join(f"<p>{esc_text(p)}</p>" for p in c["paragraphs"])
        sections += f"""
          <section id="{slug}" aria-labelledby="{slug}-title" tabindex="-1">
            <p class="chapter-time"><time datetime="{iso_dur(c["start"])}">{mmss(c["start"])}</time></p>
            <h3 id="{slug}-title">{esc_text(c["name"])}</h3>
            {paras}
          </section>"""
    nav_links = []
    if older is not None:
        nav_links.append(
            f'<a href="/episodes/{older["date"]}/">&larr; Episode '
            f'{older["episode"]} &middot; {long_date(older["date"])}</a>')
    if newer is not None:
        nav_links.append(
            f'<a href="/episodes/{newer["date"]}/">Episode '
            f'{newer["episode"]} &middot; {long_date(newer["date"])} &rarr;</a>')
    nav = ""
    if nav_links:
        nav = ('\n      <nav class="episode-nav" aria-label="More episodes">\n        '
               + "\n        ".join(nav_links) + "\n      </nav>")
    summary = description_first_content_line(ep["description"])
    if len(summary) > 200:
        summary = summary[:197].rsplit(" ", 1)[0] + "..."
    return f"""{head(ep["title"], summary)}
{masthead("episode")}
  <main id="main" class="wrap" tabindex="-1">
    <article aria-labelledby="episode-title">
      <header class="lead episode-head">
        <p class="kicker">Episode {ep["episode"]}</p>
        {meta_line(ep)}
        <h1 id="episode-title">{esc_text(ep["title"])}</h1>
        {desc_paras}
{audio_element(ep)}
{listen_actions(ep, include_episode_link=False)}
      </header>

      <div class="episode-layout">
        <nav class="chapter-nav" aria-labelledby="chapters-title">
          <h2 id="chapters-title">Chapters</h2>
          <ol role="list">{rail}
          </ol>
        </nav>

        <section class="transcript" aria-labelledby="transcript-title">
          <header>
            <h2 id="transcript-title">Transcript</h2>
            <ul class="link-list" role="list">
              <li><a href="transcript.txt" download>Plain text (.txt)</a></li>
              <li><a href="transcript.vtt" download>WebVTT (.vtt)</a></li>
            </ul>
          </header>{sections}
        </section>
      </div>{nav}
    </article>
  </main>
  <footer class="footer"><div class="wrap"><a href="/#episodes">Back to recent episodes</a></div></footer>
</body>
</html>
"""


def render_transcript_txt(ep):
    lines = [ep["title"], long_date(ep["date"]), ""]
    for c in ep["chapters"]:
        lines.append(f"{hms(c['start'])} {c['name']}")
        lines.append("")
        for p in c["paragraphs"]:
            lines.append(p)
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_transcript_vtt(ep):
    def vtt_escape(text):
        return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;"))
    out = ["WEBVTT", ""]
    chapters = ep["chapters"]
    for i, c in enumerate(chapters):
        end = chapters[i + 1]["start"] if i + 1 < len(chapters) else ep["duration"]
        out.append(f"{vtt_ts(c['start'])} --> {vtt_ts(end)}")
        out.append(vtt_escape(" ".join(c["paragraphs"])))
        out.append("")
    return "\n".join(out)


# -------------------------------------------------------------------- main

def write(rel_path, content):
    path = os.path.join(OUT, rel_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
    print(f"wrote {rel_path} ({len(content.encode('utf-8'))} bytes)")


def main():
    episodes = load_episodes()  # newest first
    write("index.html", render_home(episodes))
    write("episodes/index.html", render_archive(episodes))
    by_date_asc = sorted(episodes, key=lambda e: e["date"])
    for i, ep in enumerate(by_date_asc):
        older = by_date_asc[i - 1] if i > 0 else None
        newer = by_date_asc[i + 1] if i + 1 < len(by_date_asc) else None
        write(f"episodes/{ep['date']}/index.html",
              render_episode_page(ep, newer, older))
        write(f"episodes/{ep['date']}/transcript.txt",
              render_transcript_txt(ep))
        write(f"episodes/{ep['date']}/transcript.vtt",
              render_transcript_vtt(ep))
    write("styles.css", PROTO_CSS.rstrip("\n") + "\n" + APPEND_CSS)
    print(f"episodes built: {len(episodes)}")
    if WARNINGS:
        print(f"{len(WARNINGS)} warning(s) — see above")


if __name__ == "__main__":
    main()
