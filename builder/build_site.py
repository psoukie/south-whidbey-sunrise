#!/usr/bin/env python3
"""Build the South Whidbey Sunrise website from the episode manifests.

Renders the static site into the repository root (the published surface)
from:

  episodes/<date>/episode.json   the per-episode manifest — the show's
                                 content store (identity, description,
                                 chapters with starts and paragraphs)
  builder/site-config.json       channel-level constants

This is the website's own code and lives in the repo (Stage B of the
publish-automation build, Dec 2026): the publish Action runs it over the
accumulated manifests, so the site can be rebuilt from the manifests
alone. Production machinery (script, voices, the manifest emitter) stays
on the production machine; nothing here reads turn files, audio, or
feed-data.json.

Usage: python3 builder/build_site.py
"""

import json
import os
import re
import sys
from datetime import date as date_cls
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = ROOT
EP_ROOT = os.path.join(ROOT, "episodes")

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

def _story_summary(story):
    """A v3 story ({headline, summary, source}) renders as its summary; a v2
    bare string is already the summary."""
    return story["summary"] if isinstance(story, dict) else story


def _story_source(story):
    """A v3 story's source credit ({name, url}), carried through
    untouched for the page hierarchy redesign; v2 stories and bare
    strings have none."""
    return story.get("source") if isinstance(story, dict) else None


def _section_summaries(value):
    """A headlines section in either schema's shape, as the list of
    its stories' summaries: v3 stores a list of stories; v2 stored a
    list of strings (local) or one joined string (us / world)."""
    if value is None:
        return []
    if isinstance(value, list):
        return [_story_summary(s) for s in value]
    return [value]


def _story_dict(story):
    """A manifest story normalized to {headline, summary, source}:
    v3 dicts pass their fields through; a v2 bare string becomes a
    summary-only story (no headline, no source credit)."""
    if isinstance(story, dict):
        return {"headline": story.get("headline"),
                "summary": story.get("summary", ""),
                "source": story.get("source")}
    return {"headline": None, "summary": story, "source": None}


def _section_stories(value):
    """A headlines section as its list of normalized story dicts:
    v3 stores a list of stories; v2 stored a list of strings (local)
    or one joined string (us) — a joined string is one story here,
    exactly as the summary normalization has always treated it."""
    if value is None:
        return []
    if isinstance(value, list):
        return [_story_dict(s) for s in value]
    return [_story_dict(value)]


def _world_items(value):
    """The world section as its individual items: v3 stores a list
    of plain summary strings; v2 stored one "; "-joined string,
    which splits back into its items."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(s) for s in value]
    return [part.strip() for part in str(value).split("; ")
            if part.strip()]


def load_episodes():
    """Every episode's manifest, newest first, in the shape the page
    renderers consume: chapters as {name, start (seconds), paragraphs}.

    Schema v3 manifests carry {headline, summary, source} stories.
    The summary normalization below still runs (the U.S. / world
    sections re-join with "; ", exactly the v2 string), and alongside
    it the structured stories themselves are carried through —
    "top_story_full", "local_stories", "us_stories", "world_stories",
    and the feature dict whole — for the page hierarchy rendering
    (slug / headline / summary / source credit) that the archive and
    episode pages now share. v2 manifests pass through unchanged;
    their bare-string stories normalize to summary-only stories."""
    episodes = []
    for name in sorted(os.listdir(EP_ROOT)):
        path = os.path.join(EP_ROOT, name, "episode.json")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        chapters = [{"name": c["title"], "start": float(c["startSeconds"]),
                     "paragraphs": c["paragraphs"]}
                    for c in doc["chapters"]]
        top_story = doc.get("topStory")
        headlines = doc.get("headlines") or {}
        episodes.append({
            "date": doc["date"],
            "episode": doc["episode"],
            "title": doc["title"],
            "description": doc["description"],
            "duration": doc["audio"]["durationSeconds"],
            "file": doc["audio"]["file"],
            "audio_url": doc["audio"]["url"],
            "chapters": chapters,
            "top_story": (_story_summary(top_story)
                          if top_story else None),
            "top_story_source": (_story_source(top_story)
                                 if top_story else None),
            "feature": doc.get("feature"),
            "headlines": {
                "local": _section_summaries(headlines.get("local")),
                "us": "; ".join(_section_summaries(headlines.get("us")))
                      or None,
                "world": "; ".join(_section_summaries(
                    headlines.get("world"))) or None,
            },
            "headline_sources": {
                "local": [_story_source(s)
                          for s in headlines.get("local") or []],
                "us": [_story_source(s)
                       for s in headlines.get("us") or []],
            },
            "top_story_full": (_story_dict(top_story)
                               if top_story else None),
            "local_stories": _section_stories(headlines.get("local")),
            "us_stories": _section_stories(headlines.get("us")),
            "world_stories": _world_items(headlines.get("world")),
        })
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

/* Archive formatting pass (Dec 9, 2026): breathing room inside and
   between archive entries — padding above and below each entry, and
   a clear gap before the closing "Full summary & transcript" link.
   Scoped to .archive-list, which only the archive page carries, so
   the home page's edition list renders exactly as before. */
.archive-list > li { padding-block: 1.25rem 1.5rem; }
.archive-list .archive-more { display: inline-block; margin-block-start: 1rem; }

/* Episode hierarchy (Dec 9, 2026): the slug / headline / summary /
   source-credit story blocks shared by the archive entries and the
   episode pages' summary sections. Every rule is scoped to the new
   component classes, which the home page never carries, so nothing
   here reaches it. The slug is body size — a label, not a heading —
   set in caps by text-transform; the headline takes the serif at
   h4 size; stories breathe at the archive's established rhythm. */
.story-sections { margin-block-start: 1rem; }
.episode-head .story-sections { max-inline-size: 68ch; margin-block-end: 0.85rem; }
.story + .story, .news-block + .story { margin-block-start: 1.15rem; }
.story-slug { font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; }
.story-headline {
  font-family: var(--serif);
  font-size: 1.3rem;
  line-height: 1.2;
  margin-block: 0.2rem 0.35rem;
}
.world-list { margin: 0; padding-inline-start: 1.25rem; }
.world-list li + li { margin-block-start: 0.3rem; }

/* Episode list design (Dec 9, 2026): the compact headline entries
   shared by the archive page and the home page's Recent episodes.
   The date is the entry's heading (an h2) but takes the smaller
   size, in the sans; the Top Story headline is a styled paragraph
   — no heading element — at the larger size in the bold serif, so
   the headline leads visually while the semantics stay with the
   date. The remaining news headlines run inline, Local then U.S.,
   separated by " • ", in a muted tone. The feature's name is set
   in true small caps — lowercased by text-transform, then
   small-caps — on its own line, its headline bold below it. The
   list's own rules (the edition-list borders) separate entries.
   The whole entry is a clickable card: the date's anchor — the
   entry's only link — is stretched over the entry, nothing in
   the entry is underlined at rest, the Top Story headline
   underlines on hover, keyboard focus outlines the whole
   entry, and the closing line sits in the muted tone. */
.list-entry { padding-block: 1rem 1.25rem; position: relative; }
.list-entry a { text-decoration: none; }
.list-date a::after { content: ""; position: absolute; inset: 0; }
.list-entry:hover .list-top { text-decoration: underline; text-underline-offset: 0.21em; }
.list-date a:focus-visible { outline: none; }
.list-entry:focus-within { outline: 2px solid var(--navy); outline-offset: 4px; }
.list-date {
  font-family: var(--sans);
  font-size: 1.02rem;
  font-weight: 400;
  line-height: 1.3;
}
.list-top {
  font-family: var(--serif);
  font-size: 1.25rem;
  font-weight: 700;
  line-height: 1.3;
  margin-block-start: 0.35rem;
}
.list-news {
  font-family: var(--serif);
  color: color-mix(in srgb, var(--navy) 72%, var(--paper));
  margin-block-start: 0.3rem;
}
.list-feature-name {
  font-family: var(--sans);
  font-size: 1.06rem;
  font-variant: small-caps;
  letter-spacing: 0.03em;
  text-transform: lowercase;
  margin-block-start: 0.55rem;
}
.list-feature-headline {
  font-family: var(--serif);
  font-weight: 700;
  margin-block-start: 0.15rem;
}
.list-more {
  display: inline-block;
  margin-block-start: 0.6rem;
  color: color-mix(in srgb, var(--navy) 72%, var(--paper));
}
.all-episodes { margin-block-start: 1rem; }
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


# ------------------------------------------------------ story hierarchy
# The hierarchy presentation (Pavel, Dec 9, 2026), shared by the
# episode pages' summary sections and the home page's lead edition: a News
# block in which the Top Story and each Local and U.S. story renders
# as a body-size slug (TOP STORY / LOCAL NEWS / U.S. NEWS — the slug
# repeats per story), its newspaper headline as a heading, its
# summary, and its source credit as a parenthetical linked name
# right after the summary. World News is the exception: one heading,
# then the world items as a bullet list — no per-story headings, no
# credits. The day's feature follows the News block in the same form,
# captioned by its name.

def _credit_html(source):
    """A story's source credit: the parenthetical linked publication
    name, e.g. (<a href="…">South Whidbey Record</a>)."""
    if not source:
        return ""
    return (f' (<a href="{esc(source["url"])}">'
            f'{esc_text(source["name"])}</a>)')


def _story_html(slug_label, story, indent):
    """One story: slug, headline heading, summary with its credit.
    A summary-only story (a v2 string, or a description line the
    manifest never captured) renders as slug + summary alone."""
    lines = [f'{indent}<div class="story">',
             f'{indent}  <p class="story-slug">{esc_text(slug_label)}</p>']
    if story.get("headline"):
        lines.append(
            f'{indent}  <h4 class="story-headline">'
            f'{esc_text(story["headline"])}</h4>')
    lines.append(
        f'{indent}  <p>{esc_text(story["summary"])}'
        f'{_credit_html(story.get("source"))}</p>')
    lines.append(f'{indent}</div>')
    return "\n".join(lines)


def _world_html(items, indent):
    lis = "".join(f'\n{indent}    <li>{esc_text(text)}</li>'
                  for text in items)
    return (f'{indent}<div class="story story-world">\n'
            f'{indent}  <h4 class="story-headline">World News</h4>\n'
            f'{indent}  <ul class="world-list">{lis}\n'
            f'{indent}  </ul>\n'
            f'{indent}</div>')


def story_sections_html(top_story, local, us, world, feature, indent):
    """The full hierarchy block for one episode: the News block
    (Top Story, Local stories, U.S. stories, World News) followed by
    the feature. Empty sections are omitted; returns "" when the
    episode carries nothing at all."""
    stories = []
    if top_story:
        stories.append(_story_html("Top Story", top_story, indent + "  "))
    for story in local:
        stories.append(_story_html("Local News", story, indent + "  "))
    for story in us:
        stories.append(_story_html("U.S. News", story, indent + "  "))
    if world:
        stories.append(_world_html(world, indent + "  "))
    parts = []
    if stories:
        parts.append(f'{indent}<div class="news-block">\n'
                     + "\n".join(stories)
                     + f'\n{indent}</div>')
    if feature and feature.get("name") and feature.get("text"):
        feat = {"headline": feature.get("headline"),
                "summary": feature["text"],
                "source": feature.get("source")}
        parts.append(_story_html(feature["name"], feat, indent))
    return "\n".join(parts)


def _merge_section(desc_texts, stories):
    """Interleave a section's description lines with its manifest
    stories, matching on summary text: a matched line takes the
    manifest story (headline, source credit); an unmatched line —
    a story the v2-era manifest harvest never captured — becomes a
    summary-only story in its spoken place, so the episode page
    loses nothing it used to show. Manifest stories the description
    never mentions are appended in manifest order (defensive; the
    current catalog has none)."""
    pool = list(stories)
    merged = []
    for text in desc_texts:
        hit = next((s for s in pool if s["summary"] == text), None)
        if hit is not None:
            pool.remove(hit)
            merged.append(hit)
        else:
            merged.append({"headline": None, "summary": text,
                           "source": None})
    merged.extend(pool)
    return merged


def _desc_story_lines(ep):
    """The episode description's story lines, grouped by section in
    description order: (top, local, us, world, feature) — texts with
    their labels stripped. The earliest episodes label the top story
    "Open:" rather than "Top Story:"."""
    feature = ep["feature"] or {}
    fname = feature.get("name")
    top, local, us, world, feat = [], [], [], None, None
    for p in description_paragraphs(ep["description"]):
        if p.startswith("Top Story:"):
            top.append(p[len("Top Story:"):].strip())
        elif p.startswith("Open:"):
            top.append(p[len("Open:"):].strip())
        elif p.startswith("Local:"):
            local.append(p[len("Local:"):].strip())
        elif p.startswith("U.S.:"):
            us.append(p[len("U.S.:"):].strip())
        elif p.startswith("World:"):
            world = p[len("World:"):].strip()
        elif fname and p.startswith(fname + ":"):
            feat = p[len(fname) + 1:].strip()
    return top, local, us, world, feat


def _is_story_line(ep, p):
    """True when a description paragraph is one of the story lines
    the hierarchy block replaces (see _desc_story_lines)."""
    feature = ep["feature"] or {}
    prefixes = ["Top Story:", "Open:", "Local:", "U.S.:", "World:"]
    if feature.get("name"):
        prefixes.append(feature["name"] + ":")
    return any(p.startswith(pre) for pre in prefixes)


# Description segments omitted from the episode page's summary
# (Pavel, Dec 9, 2026): Weather, Travel and Coming up on Whidbey
# do not appear there. They remain in the feed description and in
# the episode's chapter sections, which render in full.
EPISODE_PAGE_OMITTED_PREFIXES = ("Weather:", "Travel:",
                                 "Coming up on Whidbey:")


def episode_sections_html(ep, indent):
    """The hierarchy block for an episode page: the manifest's
    stories enriched, in spoken order, by any story lines the
    description carries that the manifest never captured."""
    top_t, local_t, us_t, world_t, _feat_t = _desc_story_lines(ep)
    top = _merge_section(
        top_t, [ep["top_story_full"]] if ep["top_story_full"] else [])
    world = ep["world_stories"]
    if not world and world_t:
        world = [part.strip() for part in world_t.split("; ")
                 if part.strip()]
    return story_sections_html(
        top[0] if top else None,
        _merge_section(local_t, ep["local_stories"]),
        _merge_section(us_t, ep["us_stories"]),
        world, ep["feature"], indent)


def list_entry(ep):
    """One episode in the compact list design (Pavel, Dec 9, 2026),
    shared by the archive page (every episode) and the home page's
    Recent episodes (the latest four past episodes): static, never
    collapsible, no duration — durations live on the home page's
    lead edition and the episode pages. The date is the entry's
    heading — an h2, linked to the episode page — set in the sans
    at the smaller size; the Top Story headline follows as a styled
    paragraph (no heading element) in the bold serif at the larger
    size. The two sizes are deliberately swapped: the headline
    leads visually while the semantics stay with the date. The
    remaining news headlines — Local, then U.S., in spoken order —
    run inline, separated by " • ", in a muted tone; World carries
    no headlines and does not appear. The day's feature is
    captioned by its name in true small caps on its own line, its
    headline bold below it. A muted "Full summary, audio &
    transcript" line closes the entry, and the list's rules
    separate the entries. The whole entry is one click target:
    the date's anchor is the entry's only link, stretched over
    the entry by CSS, and the Top Story headline underlines on
    hover — no underlines at rest anywhere in the entry. The
    full hierarchy presentation lives on the episode pages and
    the home page's lead edition."""
    parts = [
        '          <li class="list-entry">',
        f'            <h2 class="list-date"><a href="/episodes/{ep["date"]}/">'
        f'{long_date(ep["date"])}</a></h2>',
    ]
    top = ep["top_story_full"]
    if top and top.get("headline"):
        parts.append(
            f'            <p class="list-top">'
            f'{esc_text(top["headline"])}</p>')
    news = [s["headline"] for s in ep["local_stories"] + ep["us_stories"]
            if s.get("headline")]
    if news:
        joined = " • ".join(esc_text(h) for h in news)
        parts.append(f'            <p class="list-news">{joined}</p>')
    feature = ep["feature"] or {}
    if feature.get("name") and feature.get("headline"):
        parts.append(
            f'            <p class="list-feature-name">'
            f'{esc_text(feature["name"])}</p>')
        parts.append(
            f'            <p class="list-feature-headline">'
            f'{esc_text(feature["headline"])}</p>')
    parts.append(
        f'            <span class="list-more">'
        f'Full summary, audio &amp; transcript</span>')
    parts.append('          </li>')
    return "\n".join(parts)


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
    # The lead edition's news takes the hierarchy treatment
    # (Pavel, Dec 9, 2026): the flat first-line summary paragraph
    # is replaced by the shared hierarchy block rendered from the
    # manifest — News block and feature — above the Weather &
    # travel section, which keeps its own presentation below,
    # untouched. An episode with no stories at all falls back to
    # the flat summary line. The Recent episodes list below takes
    # the compact list design (list_entry), capped at the four most
    # recent past episodes and closed by an "All episodes" link.
    lead_block = story_sections_html(
        latest["top_story_full"], latest["local_stories"],
        latest["us_stories"], latest["world_stories"],
        latest["feature"], "      ")
    if lead_block:
        lead_summary = lead_block
    else:
        warn(f"home lead: no stories for {latest['date']}; "
             f"falling back to the flat summary line")
        lead_summary = (
            f'      <p class="summary">'
            f'{esc_text(description_first_content_line(latest["description"]))}'
            f'</p>')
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
    recent = "\n".join(list_entry(ep) for ep in episodes[1:5])
    return f"""{head("South Whidbey Sunrise", "South Whidbey Sunrise, a weekday morning newscast for the south end of Whidbey Island.")}
{masthead("home")}
  <main id="main" class="wrap" tabindex="-1">
    <article class="lead" aria-labelledby="latest-title">
      <p class="kicker">Latest edition &middot; Episode {latest["episode"]}</p>
      {meta_line(latest)}
      <h1 id="latest-title">{esc_text(latest["title"])}</h1>
{lead_summary}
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
        <p class="all-episodes"><a href="/episodes/">All episodes</a></p>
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
    items = "\n".join(list_entry(ep) for ep in episodes)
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
    # The header's summary section takes the hierarchy form: the
    # description's story lines are replaced, at the first story
    # line's position, by the shared hierarchy block; the Weather,
    # Travel and Coming up on Whidbey paragraphs are omitted (see
    # EPISODE_PAGE_OMITTED_PREFIXES); every other description
    # paragraph (credits, Almanac) renders exactly as before.
    block = episode_sections_html(ep, "          ")
    header_parts = []
    inserted = False
    for p in description_paragraphs(ep["description"]):
        if p.startswith(EPISODE_PAGE_OMITTED_PREFIXES):
            continue
        if _is_story_line(ep, p):
            if not inserted and block:
                header_parts.append(
                    f'<div class="story-sections">\n{block}\n'
                    f'        </div>')
                inserted = True
            continue
        header_parts.append(f'<p class="ep-desc">{esc_text(p)}</p>')
    if not inserted and block:
        header_parts.append(
            f'<div class="story-sections">\n{block}\n        </div>')
    desc_paras = "\n        ".join(header_parts)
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
