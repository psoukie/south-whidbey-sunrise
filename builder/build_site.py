#!/usr/bin/env python3
"""Build the South Whidbey Sunrise website from the episode manifests.

Renders the static site into the repository root (the published surface)
from:

  episodes/<date>/episode.json   the per-episode manifest — the show's
                                 content store (identity, structured
                                 stories and segments, chapters)
  builder/site-config.json       show-level constants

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

HERE = os.path.dirname(os.path.abspath(__file__))

ROOT = os.path.dirname(HERE)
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
with open(os.path.join(HERE, "site-config.json"), encoding="utf-8") as _fh:
    EPISODE_CREDITS = json.load(_fh)["episode_credits"]


def warn(msg):
    WARNINGS.append(msg)
    print(f"WARNING: {msg}", file=sys.stderr)


# ---------------------------------------------------------------- data

def load_episodes():
    """Every schema v4 manifest, newest first, in the shape the page
    renderers consume.  Structured stories and segment fields are
    carried through directly; there is no stored flat description to
    reparse and no earlier-schema normalization."""
    episodes = []
    for name in sorted(os.listdir(EP_ROOT)):
        path = os.path.join(EP_ROOT, name, "episode.json")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        if doc.get("schema") != 4:
            raise SystemExit(
                f"{path}: schema {doc.get('schema')!r}, expected 4")
        headlines = doc["headlines"]
        episodes.append({
            "date": doc["date"],
            "episode": doc["episode"],
            "title": doc["title"],
            "meta_summary": f"Top Story: {doc['topStory']['summary']}",
            "duration": doc["audio"]["durationSeconds"],
            "file": doc["audio"]["file"],
            "audio_url": doc["audio"]["url"],
            "chapters": [{"name": c["title"],
                          "start": float(c["startSeconds"]),
                          "paragraphs": c["paragraphs"]}
                         for c in doc["chapters"]],
            "weather": doc["weather"],
            "coming_up": doc["comingUp"],
            "travel": doc["travel"],
            "almanac": doc["almanac"],
            "feature": doc["feature"],
            "top_story_full": doc["topStory"],
            "local_stories": headlines["local"],
            "us_stories": headlines["us"],
            "world_stories": headlines["world"],
        })
    episodes.sort(key=lambda e: e["date"], reverse=True)  # newest first
    return episodes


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

/* Homepage redesign (Dec 13, 2026): visual language adapted from
   Pavel's ChatGPT mockup, scoped entirely to .home so archive and
   episode pages keep their established presentation. */
.home {
  --home-ink: #344963;
  --home-rule: #bdcad6;
  --home-green: #e7ede3;
  --home-green-rule: #a3b59d;
  line-height: 1.5;
}
.home-label {
  font: 750 11px/1.4 var(--sans);
  letter-spacing: .13em;
  text-transform: uppercase;
}
.home-edition {
  display: flex; gap: 11px; flex-wrap: wrap; align-items: baseline;
  padding: 23px 0 13px; border-bottom: 1px solid var(--home-rule);
  font-size: 13px;
}
.home-edition .home-label { margin-right: 5px; }
.home-edition .home-sep { color: #52667c; }
.home-grid {
  display: grid;
  grid-template-columns: minmax(0,1.85fr) minmax(0,1fr);
  grid-template-rows: auto 1fr;
  column-gap: 36px; padding: 23px 0 27px;
}
.home-lead { grid-column: 1; grid-row: 1; min-width: 0; }
.home-more { grid-column: 1; grid-row: 2; min-width: 0; }
.home-sidebar {
  grid-column: 2; grid-row: 1 / 3; min-width: 0;
  border-left: 1px solid var(--home-rule); padding-left: 24px;
}
.home h1 {
  font-size: clamp(2.25rem,5vw,4.5rem); line-height: 1.01;
  letter-spacing: -.042em; max-inline-size: none; text-wrap: wrap;
  margin: 11px 0 13px;
}
.home h2 { font-size: 30px; line-height: 1.12; letter-spacing: -.018em; }
.home h3 { font-size: 24px; line-height: 1.14; letter-spacing: -.012em; }
.home-dek { max-width: 56ch; font-size: 17px; line-height: 1.53; color: var(--home-ink); }
.home-source { color: #52667c; font: 500 12px/1.4 var(--sans); }
.home-source-inline { font: inherit; text-decoration: none; }
.home-source:hover, .home-source:focus-visible { color: #174e7a; }
.home-player {
  margin: 28px 0 13px; background: var(--navy); color: var(--paper);
  padding: 11px 14px 14px; max-width: 580px;
}
.home-player-head {
  display: flex; align-items: baseline; justify-content: space-between;
  gap: 12px; margin-bottom: 8px;
}
.home-player strong { font-size: 14px; }
.home-duration { font: 650 12px/1 var(--sans); font-variant-numeric: tabular-nums; }
.home-player audio { margin: 0; inline-size: 100%; }
.home-listen {
  display: flex; flex-wrap: wrap; align-items: baseline;
  gap: 7px 14px; font-size: 13px;
}
.home-transcript { font-weight: 750; margin-right: 3px; }
.home-transcript:hover { color: #205d91; }
.home-platforms {
  display: flex; gap: 6px; flex-wrap: wrap; align-items: baseline;
  color: var(--home-ink);
}
.home-platforms strong { font-size: 12px; margin-right: 2px; }
.home-platforms a {
  padding: 3px 8px; background: var(--mist); color: var(--navy);
  border-radius: 4px; font-weight: 650; white-space: nowrap;
  text-decoration: none;
}
.home-platforms a:hover { background: #d1e5f6; color: #174e7a; }
.home-feature {
  margin-top: 34px; padding: 15px 17px 17px;
  border-left: 4px solid var(--home-green-rule); background: var(--home-green);
}
.home-feature .home-label { margin-bottom: 5px; }
.home-feature h2 { font-size: 27px; margin-bottom: 5px; }
.home-feature p { font-size: 14px; color: var(--home-ink); }
.home-section { margin-top: 29px; padding-top: 10px; border-top: 2px solid var(--navy); }
.home-section h2 { margin-bottom: 13px; }
.home-section p, .home-digest p, .home-digest li { font-size: 14px; color: var(--home-ink); }
.home-local h3 { font-size: 26px; }
.home-local p { margin-top: 6px; max-width: 64ch; }
.home-secondary {
  display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-top: 14px;
}
.home-secondary h3 {
  font-size: 19px; border-top: 1px solid var(--home-rule); padding-top: 9px;
}
.home-secondary > div > .home-source { display: inline-block; margin-top: 4px; }
.home-secondary p { margin-top: 5px; }
.home-weather {
  background: var(--mist); padding: 15px 19px 13px;
  border-top: 3px solid var(--water);
}
.home-weather h2, .home-travel h2, .home-sidebar-note h2, .home-about h2 { font-size: 26px; }
.home-weather p, .home-travel p, .home-sidebar-note p, .home-about p {
  font-size: 13px; color: var(--home-ink); margin-top: 8px;
}
.home-travel { margin-top: 17px; }
.home-travel h2 { margin-bottom: 1px; }
.home .home-asof { color: var(--home-ink); font-size: 11px; margin: 0 0 6px; }
.home-travel .home-prose { border-top: 1px solid var(--home-rule); padding-top: 8px; }
.home-sidebar-note { margin-top: 22px; border-top: 1px solid var(--home-rule); padding-top: 10px; }
.home-about { margin-top: 25px; border-top: 2px solid var(--navy); padding-top: 12px; }
.home-about h2 { margin-bottom: 8px; }
.home-lower {
  margin-top: 25px; border-top: 2px solid var(--navy);
  display: grid; grid-template-columns: 1fr 1fr; gap: 26px;
  padding: 17px 0 23px;
}
.home-lower > section + section { border-left: 1px solid var(--home-rule); padding-left: 20px; }
.home-lower h2, .home-recent h2 { font-size: 25px; margin-bottom: 8px; }
.home-lower h3 { font-size: 20px; margin-bottom: 5px; }
.home-lower ul { margin: 0; padding-left: 17px; }
.home-lower li + li { margin-top: 4px; }
.home-digest .home-secondary { grid-template-columns: 1fr; gap: 10px; margin-top: 10px; }
.home-digest .home-secondary h3 { font-size: 18px; }
.home-recent { container-type: inline-size; padding-top: 13px; border-top: 1px solid var(--home-rule); }
.home-episode-list { display: grid; gap: 18px; }
@container (min-width:560px) {
  .home-episode-list { grid-template-columns: repeat(2,minmax(0,1fr)); }
}
@container (width < 560px) {
  .home-episode-card + .home-episode-card {
    padding-top: 11px; border-top: 1px solid var(--home-rule);
  }
}
.home-episode-card { position: relative; min-width: 0; }
.home-episode-date {
  display: block; margin-bottom: 3px;
  font: 600 11px var(--sans); text-transform: uppercase;
}
.home-episode-card h3 { font: 700 16px/1.4 var(--serif); letter-spacing: normal; }
.home-episode-card h3 a { text-decoration: none; }
.home-episode-card h3 a::after { content: ""; position: absolute; inset: 0; }
.home-episode-card:hover h3 { text-decoration: underline; text-underline-offset: .21em; }
.home-episode-card:focus-within { outline: 2px solid var(--navy); outline-offset: 4px; }
.home-episode-card h3 a:focus-visible { outline: none; }
.home-roundup { margin-top: 4px; font: 13px/1.45 var(--serif); color: var(--home-ink); }
.home-episode-feature {
  margin-top: 9px; border-left: 3px solid var(--home-green-rule); padding-left: 10px;
}
.home-episode-feature .home-label { margin-bottom: 3px; font-size: 10px; color: var(--home-ink); }
.home-episode-feature h4 { margin: 0; font: 700 14px/1.3 var(--serif); }
.home-all { margin-top: 16px; font-size: 13px; font-weight: 700; }
@media(max-width:760px) {
  .home-edition { padding-top: 15px; }
  /* About lives in the desktop sidebar; on mobile the sidebar's
     plain wrapper dissolves so its sections can be ordered, with
     About last. No duplicated content, no JavaScript. */
  .home-grid { display: flex; flex-direction: column; padding: 0 0 27px; }
  .home-lead { order: 1; padding: 19px 0 23px; }
  .home-sidebar { display: contents; }
  .home-sidebar > * { order: 2; }
  .home-more { order: 3; padding-bottom: 23px; }
  .home-sidebar > .home-about { order: 4; }
  .home-secondary { grid-template-columns: 1fr; gap: 10px; }
  .home-lower { grid-template-columns: 1fr; gap: 15px; }
  .home-lower > section + section { border: 0; padding: 0; }
  .home-about { margin-top: 22px; }
}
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
    Schema v4 stories always carry headline, summary, and source."""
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



def episode_sections_html(ep, indent):
    """The hierarchy block, directly from the manifest's stories."""
    return story_sections_html(
        ep["top_story_full"], ep["local_stories"], ep["us_stories"],
        ep["world_stories"], ep["feature"], indent)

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

# Homepage redesign (Dec 13, 2026), adapted from Pavel's ChatGPT
# mockup. The mockup is a layout and visual-language reference only:
# every editorial string below comes verbatim from a schema v4
# manifest. Weather and travel are still prose, so no temperatures,
# routes, statuses, icons, or check times are parsed or invented.
# About occupies the future calendar's sidebar space. Every Local
# story carries its manifest summary; secondary U.S. stories remain
# heading-only for now.


def _home_source(source, inline=False):
    if not source or not source.get("url"):
        return ""
    cls = "home-source home-source-inline" if inline else "home-source"
    label = f'({source["name"]})' if inline else source["name"]
    return f'<a class="{cls}" href="{esc(source["url"])}">{esc_text(label)}</a>'


def _home_story(story, summary=True):
    parts = [f'<h3>{esc_text(story["headline"])}</h3>']
    if summary:
        credit = _home_source(story.get("source"), inline=True)
        parts.append(f'<p>{esc_text(story["summary"])}'
                     + (f' {credit}' if credit else '') + '</p>')
    else:
        credit = _home_source(story.get("source"))
        if credit:
            parts.append(credit)
    return "\n".join(parts)


def _home_stories(stories, secondary_summaries=False):
    """Every manifest story: the first with its summary, the rest in
    the mockup's secondary grid, with summaries where the section
    calls for them."""
    if not stories:
        return ""
    parts = [_home_story(stories[0], summary=True)]
    if len(stories) > 1:
        cards = "\n".join(
            '<div>\n' + _home_story(s, secondary_summaries) + '\n</div>'
            for s in stories[1:])
        parts.append(f'<div class="home-secondary">\n{cards}\n</div>')
    return "\n".join(parts)


def _home_recent_card(ep):
    day = date_cls.fromisoformat(ep["date"])
    parts = [
        '<article class="home-episode-card">',
        f'<time class="home-episode-date" datetime="{ep["date"]}">'
        f'{day.strftime("%a")} &middot; {day.strftime("%b %-d")}</time>',
        f'<h3><a href="/episodes/{ep["date"]}/">'
        f'{esc_text(ep["top_story_full"]["headline"])}</a></h3>',
    ]
    news = [s["headline"] for s in ep["local_stories"] + ep["us_stories"]
            if s.get("headline")]
    if news:
        parts.append('<p class="home-roundup">'
                     + " • ".join(esc_text(h) for h in news) + '</p>')
    feature = ep["feature"] or {}
    if feature.get("name") and feature.get("headline"):
        parts.append(
            '<div class="home-episode-feature">'
            f'<p class="home-label">{esc_text(feature["name"])}</p>'
            f'<h4>{esc_text(feature["headline"])}</h4></div>')
    parts.append('</article>')
    return "\n".join(parts)


def render_home(episodes):
    latest = episodes[0]
    top = latest["top_story_full"]
    feature = latest["feature"] or {}
    feature_html = ""
    if feature.get("name") and feature.get("text"):
        credit = _home_source(feature.get("source"), inline=True)
        feature_html = f"""
          <section class="home-feature" aria-labelledby="home-feature-title">
            <p class="home-label">{esc_text(feature["name"])}</p>
            <h2 id="home-feature-title">{esc_text(feature.get("headline") or feature["name"])}</h2>
            <p>{esc_text(feature["text"])}{' ' + credit if credit else ''}</p>
          </section>"""
    sidebar = []
    if latest["weather"]:
        sidebar.append(f"""
          <section class="home-weather" aria-labelledby="home-weather-title">
            <h2 id="home-weather-title">Island weather</h2>
            <p>{esc_text(latest["weather"])}</p>
          </section>""")
    if latest["travel"]:
        day = date_cls.fromisoformat(latest["date"])
        sidebar.append(f"""
          <section class="home-travel" aria-labelledby="home-travel-title">
            <h2 id="home-travel-title">Travel</h2>
            <p class="home-asof">From the {day.strftime("%b %-d")} morning briefing</p>
            <p class="home-prose">{esc_text(latest["travel"])}</p>
          </section>""")
    if latest["weather"] is None or latest["travel"] is None:
        warn(f"home conditions: missing Weather/Travel field in "
             f"{latest['date']} manifest")
    # The Friday mockup has neither segment; both stay on the page.
    if latest["coming_up"]:
        sidebar.append(f"""
          <section class="home-sidebar-note" aria-labelledby="home-coming-title">
            <h2 id="home-coming-title">Coming up on Whidbey</h2>
            <p>{esc_text(latest["coming_up"])}</p>
          </section>""")
    if latest["almanac"]:
        sidebar.append(f"""
          <section class="home-sidebar-note" aria-labelledby="home-almanac-title">
            <h2 id="home-almanac-title">Almanac</h2>
            <p>{esc_text(latest["almanac"])}</p>
          </section>""")
    sidebar.append(f"""
          <section class="home-about" id="about" aria-labelledby="about-title">
            <h2 id="about-title">About</h2>
            <p>{esc_text(ABOUT_TEXT)}</p>
          </section>""")
    world = "\n".join(f'<li>{esc_text(t)}</li>'
                      for t in latest["world_stories"])
    recent = "\n".join(_home_recent_card(ep) for ep in episodes[1:5])
    top_credit = _home_source(top.get("source"))
    return f"""{head("South Whidbey Sunrise", "South Whidbey Sunrise, a weekday morning newscast for the south end of Whidbey Island.")}
{masthead("home")}
  <main id="main" class="wrap home" tabindex="-1">
    <div class="home-edition"><span class="home-label">Latest edition</span><time datetime="{latest["date"]}">{long_date(latest["date"])}</time><span class="home-sep">&middot;</span><span>Episode {latest["episode"]}</span></div>
    <div class="home-grid">
      <section class="home-lead" aria-labelledby="latest-title">
        <p class="home-label">Top story</p>
        <h1 id="latest-title">{esc_text(top["headline"])}</h1>
        <p class="home-dek">{esc_text(top["summary"])}{' ' + top_credit if top_credit else ''}</p>
        <div class="home-player">
          <div class="home-player-head"><strong>Listen to the briefing</strong><span class="home-duration">{mmss(latest["duration"])}</span></div>
{audio_element(latest)}
        </div>
        <div class="home-listen">
          <a class="home-transcript" href="/episodes/{latest["date"]}/">Read the transcript</a>
          <div class="home-platforms" aria-label="Follow the podcast">
            <strong>Follow</strong>
            <a href="{APPLE}">Apple Podcasts</a>
            <a href="{SPOTIFY}">Spotify</a>
            <a href="{AMAZON}">Amazon Music</a>
            <a href="{RSS}">RSS</a>
          </div>
        </div>{feature_html}
      </section>
      <div class="home-sidebar">{''.join(sidebar)}
      </div>
      <div class="home-more">
        <section class="home-section home-local" aria-labelledby="home-local-title">
          <h2 id="home-local-title">Around Whidbey</h2>
{_home_stories(latest["local_stories"], secondary_summaries=True)}
        </section>
        <div class="home-lower">
          <section class="home-digest" aria-labelledby="home-us-title">
            <h2 id="home-us-title">U.S. News</h2>
{_home_stories(latest["us_stories"])}
          </section>
          <section class="home-digest" aria-labelledby="home-world-title">
            <h2 id="home-world-title">World News</h2>
            <ul>
{world}
            </ul>
          </section>
        </div>
        <section class="home-recent" id="episodes" aria-labelledby="recent-title">
          <h2 id="recent-title">Recent episodes</h2>
          <div class="home-episode-list">
{recent}
          </div>
          <p class="home-all"><a href="/episodes/">All episodes</a></p>
        </section>
      </div>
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
    # Credits from show configuration, the manifest hierarchy, then
    # the Almanac. Weather, Travel and Coming up on Whidbey remain in
    # the feed description and chapter sections, not this summary.
    block = episode_sections_html(ep, "          ")
    header_parts = [f'<p class="ep-desc">{esc_text(EPISODE_CREDITS)}</p>',
                    f'<div class="story-sections">\n{block}\n        </div>']
    if ep["almanac"]:
        header_parts.append(
            f'<p class="ep-desc">Almanac: {esc_text(ep["almanac"])}</p>')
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
    summary = ep["meta_summary"]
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
