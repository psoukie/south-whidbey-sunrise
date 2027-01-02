#!/usr/bin/env python3
"""South Whidbey Sunrise website: render one episode, assemble the site.

An episode is a printed newspaper. At publish, its assembled outputs
are rendered once and saved in episodes/<date>/:

  index.html      the episode page
  edition.html    the homepage edition fragment
  listing.json    the few facts listings need (date, number,
                  headlines, feature)
  rss-item.xml    the feed item (rendered on the production machine)
  transcript.txt / transcript.vtt
  episode.json    the manifest, kept as the episode's record

Assembly never reads a manifest and knows no episode schema. It
builds the homepage from the newest saved edition fragment, the
archive and recent listings from listing.json records, updates the
previous/next links between the episode-nav markers in saved pages,
and writes the shared stylesheet. Everything else in a saved page is
left byte-for-byte alone: a retroactive content change is a direct
edit to the saved HTML or XML.

Chrome and content are separated by markers in the single saved
page, never duplicated into a fragment: <!-- content --> fences
the edition (the <main>), <!-- player --> fences the audio player
and listen row inside it. Everything outside the content markers,
plus the player, is furniture: head, masthead, footer, script.
--rewrap rebuilds that furniture around the untouched news, for
every episode page and edition fragment, then assembles. It is
explicit, never part of a publish morning: a chrome bug must not
be able to break the 06:00 edition, and no publish changes every
page at once. Direct edits to chrome in a saved page are therefore
overwritten at the next rewrap, by design; edit the builder.
Credits printed in an edition are content and stay frozen. The
meta description is edition content living in the head and is
carried verbatim through a rewrap. Old pages rely on old CSS
classes; do not delete classes in a cleanup without checking them.

Usage:
  python3 builder/build_site.py --render YYYY-MM-DD
      Render and save that one episode's outputs from its manifest.
      The manifest must declare the schema this renderer knows;
      anything else is refused.
  python3 builder/build_site.py
      Assemble homepage, archive, episode links, and stylesheet
      from the saved outputs.
  python3 builder/build_site.py --rewrap
      Rebuild the chrome around every saved episode, then assemble.
"""

import json
import os
import re
import sys
from datetime import date as date_cls
from html import escape, unescape

HERE = os.path.dirname(os.path.abspath(__file__))

ROOT = os.path.dirname(HERE)
OUT = ROOT
EP_ROOT = os.path.join(ROOT, "episodes")

APPLE = "https://podcasts.apple.com/us/podcast/south-whidbey-sunrise/id6839390891"
SPOTIFY = "https://open.spotify.com/show/2NDxscDAvsZ0L2NNaIwzkB"
AMAZON = "https://music.amazon.com/podcasts/58d64354-d76d-48ee-adb2-8b4102a3e04a/south-whidbey-sunrise"
RSS = "https://southwhidbeysunrise.com/feed.xml"
SITE = "https://southwhidbeysunrise.com"
MEDIA = "https://media.southwhidbeysunrise.com"
# Boilerplate lives in site-config.json, one wording: About's
# first paragraph is the feed description's first paragraph, and
# the website credits sit beside it. Assembly injects About into
# the homepage; no saved fragment carries a copy to go stale.
with open(os.path.join(HERE, "site-config.json"), encoding="utf-8") as _fh:
    SITE_CONFIG = json.load(_fh)
WEBSITE_CREDITS = SITE_CONFIG["website_credits"]
ABOUT_PARAGRAPHS = (
    SITE_CONFIG["description"].split("\n\n")[0],
    WEBSITE_CREDITS,
)

WARNINGS = []


def warn(msg):
    WARNINGS.append(msg)
    print(f"WARNING: {msg}", file=sys.stderr)


# ---------------------------------------------------------------- data

CURRENT_SCHEMA = 6
NAV_START = "<!-- episode-nav -->"
NAV_END = "<!-- /episode-nav -->"
RECENT_PLACEHOLDER = "<!-- recent-episodes -->"
ABOUT_PLACEHOLDER = "<!-- about -->"
CONTENT_START = "<!-- content -->"
CONTENT_END = "<!-- /content -->"
PLAYER_START = "<!-- player -->"
PLAYER_END = "<!-- /player -->"


def load_episode(date):
    """One manifest, in the shape the page renderers consume. Only
    the episode being published is ever loaded; a manifest declaring
    any other schema is refused."""
    path = os.path.join(EP_ROOT, date, "episode.json")
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if doc.get("schema") != CURRENT_SCHEMA:
        raise SystemExit(
            f"{path}: schema {doc.get('schema')!r}, "
            f"this renderer knows {CURRENT_SCHEMA}")
    headlines = doc["headlines"]
    return {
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
        "cues": doc["cues"],
        "weather": doc["weather"],
        "weather_structured": doc["weatherStructured"],
        "coming_up": doc["comingUp"],
        "travel": doc["travel"],
        "travel_structured": doc["travelStructured"],
        "almanac": doc["almanac"],
        "feature": doc["feature"],
        "top_story_full": doc["topStory"],
        "local_stories": headlines["local"],
        "us_stories": headlines["us"],
        "world_stories": headlines["world"],
    }


def listing_record(ep):
    """The frozen listing facts for one episode. Deliberately tiny
    and editorial, not structural: listings need a date, a number,
    headlines, and the feature, whatever segments an edition had."""
    feature = ep["feature"] or {}
    return {
        "date": ep["date"],
        "episode": ep["episode"],
        "headline": ep["top_story_full"]["headline"],
        "roundup": [x["headline"]
                    for x in ep["local_stories"] + ep["us_stories"]
                    if x.get("headline")],
        "feature": ({"name": feature["name"],
                     "headline": feature["headline"]}
                    if feature.get("name") and feature.get("headline")
                    else None),
    }


def load_listings():
    listings = []
    for name in sorted(os.listdir(EP_ROOT)):
        path = os.path.join(EP_ROOT, name, "listing.json")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                listings.append(json.load(fh))
    listings.sort(key=lambda e: e["date"], reverse=True)  # newest first
    return listings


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



# --------------------------------------------------------------- templates

PROTO_CSS = r""":root {
  --paper: #F7FAFC;
  --navy: #13305B;
  --mist: #E8F2FB;
  --water: #9AD0FD;
  --gold: #FEC83E;
  --rule: color-mix(in srgb, var(--navy) 24%, var(--paper));
  /* Ink, not blue (Dec 30, 2026): body copy is a warm near-black
     and headings a navy-black, so the navy itself is left to the
     masthead, rules, and links. --home-muted below is darkened
     just enough for 4.5:1 on every surface it sits on -- paper,
     weather cream, travel mist -- and the ink darkened with it,
     so the hierarchy between them survives. */
  --ink: #22211f;
  --heading: #101a29;
  /* Type (Dec 30, 2026): Literata body copy, Archivo headings,
     furniture, and caps kickers at regular width (Expanded was
     tried the same day and read too wide in context). Kickers and
     the footer wear --home-muted, the source-attribution color.
     Two families, from Google Fonts (link in the chrome head);
     the fallbacks are what a reader gets if it never arrives. */
  --serif: "Literata", Georgia, serif;
  --sans: "Archivo", system-ui, sans-serif;
}

* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font: 1rem/1.6 var(--serif);
  font-optical-sizing: auto;
}
/* Links wear the navy the ink gave up (Dec 30, 2026): chapter
   names, the listen row, episode cards, prev/next, downloads.
   Two exceptions: the mastheads, paper on navy already, and
   links inside pale text -- source attribution (.home-source)
   and the footer stay muted, as they were. */
a { color: var(--navy); text-underline-offset: 0.21em; }
.masthead a, .mini-bar a, .footer a { color: inherit; }
.skip-link { color: var(--ink); }
a:hover { text-decoration-thickness: 0.14em; }
:focus-visible { outline: 2px solid var(--navy); outline-offset: 4px; }
[id] { scroll-margin-block-start: 1rem; }
h1, h2, h3 { margin: 0; }
/* Headings are sans over serif text; furniture (nav, edition
   line, player row, weather/travel boxes, chapter rail,
   footer) stays sans too. Everything else is body copy. */
h1, h2, h3, h4 { font-family: var(--sans); font-weight: 700; line-height: 1.12; color: var(--heading); }
.masthead, .mini-bar, .home-edition, .home-listen, .chapter-nav,
.footer, .home-weather, .home-travel, .home-all, .meta, .actions
  { font-family: var(--sans); }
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
.meta, .sample-note { font-size: 0.875rem; }
.kicker {
  font-family: var(--sans); font-weight: 650;
  font-size: 11px;
  letter-spacing: .14em; text-transform: uppercase; line-height: 1.3;
  color: var(--home-muted);
}
.meta { display: flex; flex-wrap: wrap; gap: 0.15rem 0.6rem; margin-block: 0.45rem 0.85rem; }
.meta time + time::before { content: "·"; margin-inline-end: 0.6rem; }
.summary { max-inline-size: 64ch; margin-block-start: 1rem; font-size: clamp(1rem, 2vw, 1.2rem); line-height: 1.58; }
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
.transcript { max-inline-size: 68ch; font-size: 17px; line-height: 1.68; }
.transcript header { margin-block-end: 1.05rem; }
.transcript section { border-block-start: 1px solid var(--rule); padding-block: 1.05rem; }
.transcript section:target { border-block-start: 3px solid var(--navy); }
.transcript h3 { margin-block: 0.3rem 0.5rem; }
.footer { padding-block: 1rem; border-block-start: 1px solid var(--rule); font-size: 13px; line-height: 1.55; color: var(--home-muted); }
.footer p + p { margin-block-start: 0.3rem; }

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
:root {
  --mini-w: clamp(4rem, 11vw, 6rem);
  --mini-h: calc(var(--mini-w) * 0.6322 + 0.8rem);
  /* Horizontal masthead logo, sized off the mini icon so the two
     scale together: its icon art ends up about a fifth larger than
     the mini bar's at every viewport. */
  --logo-w: calc(var(--mini-w) * 3.8);
}
/* translateZ(0) promotes the masthead to its own compositing layer:
   WebKit paints a stuck sticky element on a promoted layer above a
   plain positioned sibling regardless of z-index, so without this
   the mini bar stayed on top of the masthead when scrolled back to
   the top. On the same plane, z-index 6 vs 5 resolves as intended. */
.masthead { position: relative; z-index: 6; transform: translateZ(0); background: var(--navy); overflow: hidden; }
.masthead-inner { padding-block: 0.9rem; }
.skip-link { z-index: 20; }
/* The icons differ in size but share a center, so uncovering the
   mini bar does not jump the sun left or right: the mini icon's
   center sits at 0.5004 of its file width (63.8/127.5), the
   horizontal logo's at 0.2052 of its (71.1/346.56). The logo's
   baked-in navy padding absorbs the negative margin. */
/* Scoped to the horizontal lockup: frozen episode pages still carry
   the square .logo-full, which keeps its own size below. */
.brand-horizontal { margin-inline-start: calc(var(--mini-w) * 0.5004 - var(--logo-w) * 0.2052); }
.brand-horizontal .logo-horizontal { inline-size: var(--logo-w); }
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
  inline-size: var(--mini-w);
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
/* Mobile hamburger menus, no JavaScript: a <details> in each
   masthead, shown only where the inline nav would wrap below the
   horizontal logo. The breakpoint is derived, not a device width:
   below about 36rem the mini icon sits at its 4rem floor, so the
   logo occupies 3.8 * 4rem less its 1.12rem negative margin, about
   14.1rem; the three links and their gaps take about 10.1rem and
   the column gap 0.75rem. That needs a 25rem wrap, i.e. a 27rem
   viewport (the wrap is 100% - 2rem); 28rem leaves a little room
   for font variation. Above it, logo and nav share the line at
   every width, because both scale with the viewport.
   Everything is scoped to .masthead-horizontal and .mini-bar-menu,
   classes only the builder's current masthead carries: frozen
   episode pages keep the square logo and their inline nav exactly
   as published. The mini bar stays an aria-hidden visual duplicate;
   its summary and links carry tabindex="-1", like its other links,
   so touch users get the menu without a duplicate tab or
   assistive-technology path. The accessible menu is the masthead's. */
.menu { display: none; }
@media (max-width: 28rem) {
  .masthead-horizontal .site-nav, .mini-bar-menu .mini-nav { display: none; }
  .masthead-horizontal .menu, .mini-bar-menu .menu { display: block; flex: none; }
  .masthead-horizontal .masthead-inner { flex-wrap: nowrap; }
  /* The panels hang below their bars, so the bars must stop clipping
     them. The logo's negative margin reaches a fraction of a rem
     past the left edge; leftward overflow makes no scrollbar. */
  .masthead-horizontal, .mini-bar-menu { overflow: visible; }
  /* An open mini menu outranks the masthead (z-index 6): scrolled
     back to the top with the menu open, the pinned bar and its panel
     sit over the masthead instead of the panel peeking out below it.
     Closing the menu restores the usual uncovering. */
  .mini-bar-menu:has(.menu[open]) { z-index: 7; }
  .menu summary {
    display: flex;
    align-items: center;
    justify-content: center;
    inline-size: 44px;
    block-size: 44px;
    cursor: pointer;
    list-style: none;
  }
  .menu summary::-webkit-details-marker { display: none; }
  .menu-bars, .menu-bars::before, .menu-bars::after {
    display: block;
    inline-size: 22px;
    block-size: 2px;
    background: var(--paper);
  }
  .menu-bars { position: relative; }
  .menu-bars::before, .menu-bars::after { content: ""; position: absolute; inset-inline-start: 0; }
  .menu-bars::before { inset-block-start: -7px; }
  .menu-bars::after { inset-block-start: 7px; }
  /* Open, the bars become an X: the middle bar fades out and the
     outer two move to the center and cross. Gold, as before. */
  .menu[open] .menu-bars::before, .menu[open] .menu-bars::after { background: var(--gold); }
  .menu[open] .menu-bars { background: transparent; }
  .menu[open] .menu-bars::before { transform: translateY(7px) rotate(45deg); }
  .menu[open] .menu-bars::after { transform: translateY(-7px) rotate(-45deg); }
  @media (prefers-reduced-motion: no-preference) {
    .menu-bars, .menu-bars::before, .menu-bars::after {
      transition: transform 160ms ease, background-color 160ms ease;
    }
  }
  /* Tap anywhere to close, still no JavaScript (Jan 1, 2027):
     the menu is a <details>, not :target, so the open summary
     itself carries a transparent full-screen backdrop -- any
     tap outside the panel lands on the summary and toggles it
     shut, exactly as tapping the X does. The panel follows the
     summary in the document and is positioned, so it paints
     above the backdrop and its links stay tappable. Explicit
     size, not inset: 0: the masthead's translateZ(0) makes it
     the containing block for fixed descendants, so inset: 0
     would cover only the masthead; 100vw/100dvh from its top
     covers the viewport it sits in. The mini bar is untransformed,
     so there the same rule is plain viewport-fixed. Swiping
     still scrolls; only a tap closes. */
  .menu[open] summary::before {
    content: "";
    position: fixed;
    top: 0;
    left: 0;
    inline-size: 100vw;
    block-size: 100dvh;
    cursor: pointer;
  }
  .menu-panel {
    position: absolute;
    inset-block-start: 100%;
    inset-inline: 0;
    background: var(--navy);
    color: var(--paper);
    border-block-end: 2px solid var(--gold);
  }
  .menu-panel ul {
    inline-size: min(100% - 2rem, 68rem);
    margin: 0 auto;
    padding: 0.4rem 0 0.7rem;
    list-style: none;
  }
  .menu-panel li + li { border-block-start: 1px solid color-mix(in srgb, var(--paper) 18%, var(--navy)); }
  .menu-panel a {
    display: flex;
    align-items: center;
    min-block-size: 48px;
    text-decoration: none;
    font-weight: 600;
    font-size: 1rem;
  }
  .menu-panel a:hover, .menu-panel a[aria-current] {
    text-decoration: underline;
    text-decoration-color: var(--gold);
    text-decoration-thickness: 2px;
  }
}
/* Anchors land below the pinned mini bar, not under it. */
[id] { scroll-margin-block-start: calc(var(--mini-h) + 0.5rem); }

/* Homepage redesign (Dec 13, 2026): visual language adapted from
   Pavel's ChatGPT mockup, scoped to .home. Episode pages reuse the
   same .home edition layout as previous editions, and the short
   episode listing below is shared with the archive page. Headline
   sizes are in rem and no root font size is set, so they
   intentionally follow the reader's browser/root preference. */
:root {
  --home-muted: #5b6f83;
  --home-rule: #bdcad6;
}
.home { line-height: 1.5; }
.home-label {
  font-family: var(--sans); font-weight: 650;
  font-size: 11px; line-height: 1.3;
  letter-spacing: .14em;
  text-transform: uppercase;
  color: var(--home-muted);
}
.home-edition {
  display: flex; gap: 11px; flex-wrap: wrap; align-items: baseline;
  padding: 23px 0 13px; border-bottom: 1px solid var(--home-rule);
  font-size: 13px;
}
.home-edition .home-label { margin-right: 5px; }
.home-edition .home-sep { color: var(--home-muted); }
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
  font-size: 2.5rem; line-height: 1.04; font-weight: 760;
  letter-spacing: -.028em; max-inline-size: none; text-wrap: wrap;
  margin: 11px 0 13px;
}
.home h2 { font-size: 1.8rem; line-height: 1.08; letter-spacing: -.022em; }
.home h3 { font-size: 1.5rem; line-height: 1.12; letter-spacing: -.016em; }
.home-dek { max-width: 56ch; font-size: 18.5px; line-height: 1.55; color: var(--ink); }
.home-source { color: var(--home-muted); font: 500 12px/1.4 var(--sans); }
.home-source-inline { font: inherit; text-decoration: none; }
.home-source:hover, .home-source:focus-visible { color: #174e7a; }
/* One quiet text line under the player: transcript first, then
   the podcast services as plain links. No pills or icons. */
.home-listen { font-size: 13px; margin-top: 13px; color: var(--ink); }
.home-listen a {
  text-decoration: underline; text-decoration-thickness: 1px;
  text-decoration-color: var(--home-rule); text-underline-offset: .18em;
}
.home-listen a:hover, .home-listen a:focus-visible {
  color: var(--navy); text-decoration-color: currentColor;
}
.home-transcript { font-weight: 700; color: var(--navy); }
.home-also { color: var(--home-muted); margin-left: 14px; }
.home-service { white-space: nowrap; }
.home-service .home-sep { color: var(--home-muted); }
/* A newspaper department, not a callout: thick-thin double rule,
   then slug, headline, and text. */
.home-feature {
  position: relative; margin-top: 34px; padding-top: 13px;
  border-top: 3px solid var(--navy);
}
.home-feature::before {
  content: ""; position: absolute; top: 2px; left: 0; right: 0;
  border-top: 1px solid var(--navy);
}
.home-feature .home-label { margin-bottom: 5px; }
.home-feature h2 { font-size: 1.7rem; margin-bottom: 5px; }
/* Literata is bumped where 13-14px system sans was set: a book
   serif at 14px is smaller on the page than Segoe/SF. */
/* Not the kicker: .home-feature p would outrank .home-label
   and set the day feature's kicker at body size (it did,
   until Pavel spotted it Dec 30, 2026). */
.home-feature p:not(.home-label) { font-size: 15.5px; line-height: 1.58; color: var(--ink); }
.home-section { margin-top: 29px; padding-top: 10px; border-top: 2px solid var(--navy); }
.home-section h2 { margin-bottom: 13px; }
.home-section p, .home-digest p, .home-digest li { font-size: 15.5px; line-height: 1.58; color: var(--ink); }
.home-local h3 { font-size: 1.625rem; }
.home-local p { margin-top: 6px; max-width: 64ch; }
/* Around Whidbey is one two-column newspaper block, like
   U.S./World below: the lead story keeps its larger headline but
   sits in a column with the rest, in reading order, instead of
   running across the section over half-width dividers. The
   secondary wrapper dissolves so every story flows in the same
   columns; a one-story day has no wrapper and stays full width. */
.home-local:has(.home-secondary) {
  columns: 2; column-gap: 26px;
  column-rule: 1px solid var(--home-rule);
}
.home-local h2 { column-span: all; }
.home-secondary { display: contents; }
.home-local > h3 { break-after: avoid; }
.home-local > p { break-inside: avoid; }
.home-secondary > div { break-inside: avoid; margin-top: 14px; }
.home-secondary h3 {
  font-size: 1.1875rem; border-top: 1px solid var(--home-rule); padding-top: 9px;
}
.home-secondary p { margin-top: 5px; }
.home-weather {
  background: color-mix(in srgb, var(--gold) 14%, var(--paper));
  padding: 15px 19px 13px;
  border-top: 3px solid color-mix(in srgb, var(--gold) 58%, var(--home-rule));
}
.home-weather h2, .home-travel h2, .home-sidebar-note h2, .home-about h2 { font-size: 1.625rem; }
.home-weather p, .home-travel p {
  font-size: 13px; color: var(--ink); margin-top: 8px;
}
/* Body text on the weather yellow wears the navy (Jan 1,
   2027), the one exception to ink: warm near-black on cream
   goes muddy, navy stays a printed color. Kickers, muted
   lows and weekdays, and the red hazard word keep theirs. */
.home-weather p { color: var(--navy); }
.home-sidebar-note p, .home-about p {
  font-size: 14.5px; line-height: 1.58; color: var(--ink); margin-top: 8px;
}
.home-travel {
  margin-top: 17px; padding: 15px 19px 13px;
  background: var(--mist);
  border-top: 3px solid var(--water);
}
.home-travel h2 { margin-bottom: 1px; }
.home .home-asof { color: var(--ink); font-size: 11px; margin: 0 0 6px; }
.home-sidebar-note { margin-top: 22px; border-top: 1px solid var(--home-rule); padding-top: 10px; }
.home-about { margin-top: 25px; border-top: 2px solid var(--navy); padding-top: 12px; }
.home-about h2 { margin-bottom: 8px; }
/* U.S. and World are one newspaper block, not two independent
   columns: the stories flow in reading order and the browser
   balances the two columns, so a four-story U.S. day does not
   leave World stranded over white space. */
.home-lower {
  margin-top: 25px; border-top: 2px solid var(--navy);
  columns: 2; column-gap: 26px;
  column-rule: 1px solid var(--home-rule);
  padding: 17px 0 23px;
}
.home-lower > section + section { margin-top: 22px; }
.home-lower h2, .home-recent h2 { font-size: 1.5625rem; margin-bottom: 8px; }
.home-lower h2 { break-after: avoid; }
.home-lower h3 { font-size: 1.25rem; margin-bottom: 5px; }
.home-digest-story { break-inside: avoid; }
.home-digest-story + .home-digest-story {
  margin-top: 14px; border-top: 1px solid var(--home-rule);
  padding-top: 9px;
}
.home-digest-story + .home-digest-story h3 { font-size: 1.125rem; }
.home-world { break-inside: avoid; }
.home-lower ul { margin: 0; padding-left: 17px; }
.home-lower li { break-inside: avoid; }
.home-lower li + li { margin-top: 4px; }
/* Short episode listing, shared by Recent episodes and the
   archive: date slug, linked top headline (the whole card is the
   target), bullet-joined roundup, then the feature slug and
   headline. */
.home-recent, .archive-listing { container-type: inline-size; }
/* The department rule, not a hairline (Jan 1, 2027): Recent
   Episodes is a department of the paper, so it opens with
   the same 2px navy as Around Whidbey and About. */
/* The day feature's double rule, inverted: thin above thick.
   Same 2px gap and same total height, so the heading sits
   exactly as far below the rule as the feature's kicker does
   (hence 15px of padding under a 1px border, not 13). */
.home-recent {
  position: relative; padding-top: 15px;
  border-top: 1px solid var(--navy);
}
.home-recent::before {
  content: ""; position: absolute; top: 2px; left: 0; right: 0;
  border-top: 3px solid var(--navy);
}
.archive-listing { margin-block: 1.5rem 3.5rem; }
/* White space separates the episodes, in one column and two:
   no horizontal dividers. The gaps carry the full separation
   the cards had when padding and a hairline shared the job. */
.episode-list { position: relative; display: grid; gap: 30px; }
@container (min-width:560px) {
  /* Two columns, with a single unbroken hairline down the
     gutter: drawn by the list itself, full height, centered
     in the column gap (the columns are equal, so the gutter's
     center is the list's), and deaf to the pointer so the
     clickable cards are untouched. */
  .episode-list {
    grid-template-columns: repeat(2,minmax(0,1fr));
    column-gap: 37px; row-gap: 28px;
  }
  .episode-list::before {
    content: ""; position: absolute; top: 0; bottom: 0;
    left: calc(50% - .5px);
    border-left: 1px solid var(--home-rule);
    pointer-events: none;
  }
}
.episode-card { position: relative; min-width: 0; line-height: 1.5; }
.episode-date {
  display: block; margin-bottom: 3px;
  font-family: var(--sans); font-weight: 650; font-size: 11px;
  line-height: 1.3; letter-spacing: .08em; text-transform: uppercase;
  color: var(--home-muted);
}
.episode-card > h2, .episode-card > h3 {
  font: 700 1.02rem/1.32 var(--sans); letter-spacing: -.01em;
}
.episode-card > :is(h2, h3) a { text-decoration: none; }
.episode-card > :is(h2, h3) a::after { content: ""; position: absolute; inset: 0; }
.episode-card:hover > :is(h2, h3) { text-decoration: underline; text-underline-offset: .21em; }
.episode-card:focus-within { outline: 2px solid var(--navy); outline-offset: 4px; }
.episode-card > :is(h2, h3) a:focus-visible { outline: none; }
.episode-roundup { margin-top: 4px; font: 14.5px/1.5 var(--serif); color: var(--ink); }
.episode-feature { margin-top: 9px; }
.episode-feature-label {
  margin-bottom: 3px; font-family: var(--sans); font-weight: 650;
  font-size: 10px; line-height: 1.3;
  letter-spacing: .14em; text-transform: uppercase; color: var(--home-muted);
}
.episode-feature :is(h3, h4) { margin: 0; font: 700 .9rem/1.3 var(--sans); }
/* The archive link closes the listing: a hairline and air above
   it, so it does not sit on the last card (mobile or desktop). */
.home-all {
  margin-top: 22px; padding-top: 13px;
  border-top: 1px solid var(--home-rule);
  font-size: 13px; font-weight: 700;
}
.edition-credits {
  margin-top: 25px; padding-top: 12px;
  border-top: 1px solid var(--home-rule);
  font-size: 14px; line-height: 1.55; color: var(--ink);
}
.home .chapter-nav h2, .home .transcript h2 { font-size: 1.5625rem; }
.home .transcript h3 { font-size: 1.25rem; }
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
  .home-local:has(.home-secondary) { columns: 1; }
  .home-lower { columns: 1; }
  .home-about { margin-top: 22px; }
  .home h1 { font-size: 2rem; }
  .home h2 { font-size: 1.44rem; }
  .home h3 { font-size: 1.25rem; }
  .home-feature h2 { font-size: 1.36rem; }
  .home-local h3 { font-size: 1.3rem; }
  .home-weather h2, .home-travel h2, .home-sidebar-note h2,
  .home-about h2 { font-size: 1.3rem; }
  .home-lower h2, .home-recent h2 { font-size: 1.25rem; }
  .home-lower h3 { font-size: 1.1875rem; }
  .home-secondary h3 { font-size: 1.1875rem; }
  .home-digest-story + .home-digest-story h3 { font-size: 1.125rem; }
  .home .chapter-nav h2, .home .transcript h2 { font-size: 1.25rem; }
  .home .transcript h3 { font-size: 1.125rem; }
}

/* Structured weather and travel boxes (schema v6, Dec 25, 2026):
   Pavel's settled design. Headings recede to kickers; weather is
   newspaper day columns (equal columns, hairlines, icon, high large,
   low muted beneath, no HIGH/TONIGHT labels), a summary sentence
   below, a hazard line when real. Travel is words only, no status
   icons: "Clear" recedes at the right, the trouble label in amber or
   red does the alarming, and route names keep identical weight and
   color in every state -- people learn their row. Scoped to the new
   .wt- classes throughout: frozen pages carry the prose boxes above
   and share this stylesheet, so nothing here may restyle them. */
.home-weather.wt-weather {
  background: #fdf3d8; border-top: 3px solid #e3c97a; padding: 12px 16px;
}
.home-travel.wt-travel { padding: 12px 16px; margin-top: 14px; }
.wt-weather h2.wt-kick, .wt-travel h2.wt-kick {
  font-family: var(--sans); font-weight: 650; font-size: 11px; line-height: 1.3;
  letter-spacing: .14em;
  text-transform: uppercase; margin: 0 0 9px;
}
.wt-weather h2.wt-kick { color: #7a6420; }
.wt-travel h2.wt-kick { color: #3d6285; }
.wt-kick span { color: var(--home-muted); font-weight: normal; letter-spacing: .06em; }
.wt-days { display: flex; text-align: center; }
.wt-day { flex: 1; padding: 0 4px; min-width: 0; }
.wt-day + .wt-day { border-left: 1px solid #d8cfae; }
.wt-dow { font-family: var(--sans); font-weight: 650; font-size: 11px; line-height: 1.3; letter-spacing: .14em; text-transform: uppercase; color: var(--home-muted); }
.wt-day svg { display: block; margin: 0 auto; }
.wt-hi { font-family: var(--sans); font-size: 26px; font-weight: 700; letter-spacing: -.02em; line-height: 1.05; color: var(--navy); }
.wt-lo { font-size: 13px; color: var(--home-muted); line-height: 1.3; }
.wt-cond { font-size: 10.5px; color: var(--navy); line-height: 1.25; margin-top: 2px; }
.wt-weather p.wt-sum {
  font-size: 12.5px; color: var(--navy); line-height: 1.45;
  border-top: 1px solid #d8cfae; margin-top: 10px; padding-top: 8px;
}
.wt-weather p.wt-haz { font-size: 12.5px; margin-top: 5px; color: var(--navy); line-height: 1.45; }
.wt-haz b { color: #982f2a; }
.wt-route {
  display: flex; align-items: flex-start; gap: 10.4px;
  border-top: 1px solid #bdcad6; padding: 7px 0; font-size: 12.5px;
}
.wt-ti { width: 24px; flex: none; }
.wt-ti svg { display: block; }
.wt-rn { flex: 1; min-width: 0; }
.wt-route .wt-name { font-size: 13px; font-weight: bold; color: var(--heading); }
.wt-det { font-size: 12px; color: var(--ink); line-height: 1.4; margin-top: 1px; }
.wt-amb { color: #8f6309; }
.wt-red { color: #982f2a; }
.wt-ok {
  font-family: var(--sans); font-weight: 650; font-size: 10.5px; line-height: 1.3;
  letter-spacing: .14em; text-transform: uppercase;
  color: var(--home-muted); padding-top: 4px;
}

/* Department kickers and builder-set columns (Dec 25, 2026):
   Around Whidbey, U.S. News, and World News recede to the same
   kicker as the day feature. Around Whidbey and U.S. News take a
   full-width line of their own, with the two columns starting
   under it; World News deliberately keeps its kicker in the
   column flow. The columns are no longer CSS multi-column: the
   builder estimates each story's height, decides the split, and
   writes two explicit columns with the horizontal hairlines
   between stories as real elements, so no divider can ever land
   at the top of a column (see _dept_columns). Scoped to the new
   .dept- classes throughout, like the .wt- boxes above: frozen
   pages carry .home-local / .home-lower and share this
   stylesheet, so those rules stay exactly as they are and
   nothing here may restyle them. */
.dept { margin-top: 29px; padding-top: 11px; border-top: 2px solid var(--navy); }
.dept-lower { margin-top: 25px; padding-bottom: 23px; }
/* The .home-label kicker, restated for an h2: .home h2 outranks
   .home-label, so wearing that class would not take. */
.home h2.dept-kick {
  font-family: var(--sans); font-weight: 650;
  font-size: 11px; line-height: 1.3;
  letter-spacing: .14em;
  text-transform: uppercase;
  color: var(--home-muted);
  margin-bottom: 10px;
}
.dept-cols {
  display: grid;
  grid-template-columns: repeat(2,minmax(0,1fr));
}
/* The gutter hairline is the right column's own border: grid
   stretch makes both columns the row's height, so the rule runs
   unbroken however uneven the stories are. 13px each side is
   the old 26px column gap. */
.dept-col { min-width: 0; }
.dept-cols > .dept-col:first-child { padding-right: 13px; }
.dept-cols > .dept-col:last-child {
  border-left: 1px solid var(--home-rule); padding-left: 13px;
}
/* The story divider the builder injects between stories in a
   column: the old 14px above the hairline, 9px below it. */
.dept-rule {
  border: 0; border-top: 1px solid var(--home-rule);
  margin: 14px 0 9px;
}
/* World after a U.S. story gets air, not a hairline: a hairline
   divides stories inside a department, and the kicker already
   says the department changed (the old block used the same 22px
   between its sections). Stacked on mobile the same element
   becomes a hairline, below: in one column every story is
   divided from the next, World included. */
.dept-gap { height: 22px; }
/* The separator between the columns, for the stacked layout
   only: without it the last story of the left column would run
   straight into the first of the right on mobile. */
.dept-join { display: none; }
.dept-story p, .dept-world li { font-size: 15.5px; line-height: 1.58; color: var(--ink); }
.dept-story p { margin-top: 5px; }
.dept-full p { max-width: 64ch; }
/* Headline sizes by editorial order, assigned by the builder --
   in explicit columns a story's neighbours no longer say what
   it is, so sibling selectors cannot. Same sizes as the
   multi-column block they replace. */
.home .dept-local-lead h3 { font-size: 1.625rem; }
.home .dept-local h3 { font-size: 1.1875rem; }
.home .dept-us-lead h3 { font-size: 1.25rem; }
.home .dept-us h3 { font-size: 1.125rem; }
.dept-world ul { margin: 0; padding-left: 17px; }
.dept-world li + li { margin-top: 4px; }
@media(max-width:760px) {
  .dept-cols { grid-template-columns: minmax(0,1fr); }
  .dept-cols > .dept-col:first-child { padding-right: 0; }
  .dept-cols > .dept-col:last-child { border-left: 0; padding-left: 0; }
  .dept-join { display: block; }
  /* One column: a divider between every story, and before
     World -- whether World followed a story in its column or
     started the right one with nothing above it. */
  .dept-gap {
    height: auto; border-top: 1px solid var(--home-rule);
    margin: 14px 0 9px;
  }
  .home .dept-local-lead h3 { font-size: 1.3rem; }
  .home .dept-local h3 { font-size: 1.1875rem; }
  .home .dept-us-lead h3 { font-size: 1.1875rem; }
  .home .dept-us h3 { font-size: 1.125rem; }
}

/* Transcript page (Dec 29, 2026): subtle speaker names on change,
   no timestamps in the text flow, a play button per chapter that
   seeks the in-page player. New markup carries new classes
   (.chapter-row, .chapter-play, .speaker), so frozen pages keep
   their printed layout and their timestamps; the one shared rule
   is the chapter rail's underline, quiet at rest everywhere and
   blue on hover -- chrome, not content. The play button alone
   turns sunrise gold. */
.chapter-nav a { text-decoration: none; }
.chapter-nav a:hover {
  text-decoration: underline;
  text-decoration-color: var(--navy);
  text-decoration-thickness: 2px;
}
.chapter-row {
  display: flex; gap: .6rem; align-items: baseline;
  padding-block: .48rem; min-block-size: 44px;
  border-block-start: 1px solid var(--rule);
}
.chapter-row a {
  display: inline; border: 0; padding: 0; min-block-size: 0;
}
.chapter-play {
  flex: none; border: 0; background: none; color: var(--navy);
  cursor: pointer; font-size: .8rem; line-height: 1; padding: .2rem;
}
.chapter-play:hover { color: #b8860b; }
.transcript .speaker {
  font-family: var(--sans); font-size: .78rem; font-weight: 650;
  letter-spacing: .08em; text-transform: uppercase; line-height: 1.3;
  color: var(--home-muted);
  margin-block: 1.1rem 0;
}
/* The label belongs to the paragraph under it: no paragraph rhythm
   between the speaker's name and their first line. */
.transcript .speaker + p { margin-block-start: 0; }
"""


def head(title, meta_desc, path="/", og_type="website"):
    # Link previews (Apple Podcasts' "From This Episode" card,
    # Messages, WhatsApp) read this head, not the feed.  og:title
    # duplicates <title> deliberately: one naming system.  The show
    # og:image is the show cover; the square icon slot is the sun alone.  Raster icons live at the site root, in the repo;
    # og:image stays the canonical cover on the media domain.
    # No SVG favicon: it would override the per-size raster crops
    # (tighter at 16/32 px, roomier large) in browsers that prefer it,
    # and Apple previews ignore SVG anyway. Icons are the sun alone.
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{esc(meta_desc)}">
  <title>{esc_text(title)}</title>
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:site_name" content="South Whidbey Sunrise">
  <meta property="og:type" content="{og_type}">
  <meta property="og:url" content="{SITE}{path}">
  <meta property="og:description" content="{esc(meta_desc)}">
  <meta property="og:image" content="{MEDIA}/south-whidbey-sunrise-cover.png">
  <meta property="og:image:width" content="3000">
  <meta property="og:image:height" content="3000">
  <meta property="og:image:alt" content="South Whidbey Sunrise">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Archivo:wght@400..800&amp;family=Literata:ital,opsz,wght@0,7..72,400..700;1,7..72,400..700&amp;display=swap" rel="stylesheet">
  <link rel="stylesheet" href="/styles.css">
  <link rel="icon" type="image/png" sizes="512x512" href="/icon-512.png">
  <link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png">
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png">
  <link rel="icon" type="image/png" sizes="16x16" href="/favicon-16.png">
  <link rel="icon" href="/favicon.ico" sizes="48x48">
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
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
  <div class="mini-bar mini-bar-menu" aria-hidden="true">
    <div class="wrap mini-bar-inner">
      <a class="mini-brand" href="/" tabindex="-1"><img src="/south-whidbey-sunrise-logo-icon.svg" width="128" height="81" alt=""></a>
      <nav class="mini-nav">
        <ul>
{mini_item("/", "Home")}
{mini_item("/episodes/", "Episodes")}
{mini_item("/#about", "About")}
        </ul>
      </nav>
      <details class="menu">
        <summary tabindex="-1" aria-label="Menu"><span class="menu-bars"></span></summary>
        <nav class="menu-panel">
          <ul>
{mini_item("/", "Home")}
{mini_item("/episodes/", "Episodes")}
{mini_item("/#about", "About")}
          </ul>
        </nav>
      </details>
    </div>
  </div>
  <header class="masthead masthead-horizontal">
    <div class="wrap masthead-inner">
      <a class="brand brand-horizontal" href="/"><img class="logo-horizontal" src="/south-whidbey-sunrise-logo-web-horizontal.svg" width="347" height="102" alt="South Whidbey Sunrise home"></a>
      <nav class="site-nav" aria-label="Main">
        <ul>
{item("/", "Home", home_cur)}
{item("/episodes/", "Episodes", ep_cur)}
          <!-- A future Events section can link to /events/ here. -->
{item("/#about", "About")}
        </ul>
      </nav>
      <details class="menu">
        <summary aria-label="Menu"><span class="menu-bars" aria-hidden="true"></span></summary>
        <nav class="menu-panel" aria-label="Main">
          <ul>
{item("/", "Home", home_cur)}
{item("/episodes/", "Episodes", ep_cur)}
{item("/#about", "About")}
          </ul>
        </nav>
      </details>
    </div>
  </header>
"""


def player_html(audio_url, transcript_href):
    """The player and listen row: chrome, fenced by markers even
    though it sits inside the edition. Service URLs will change
    someday; that is furniture, not news. preload="metadata" so
    the player shows the real duration instead of 0:00 / 0:00,
    for a few kilobytes of header."""
    return f"""      {PLAYER_START}
      <audio controls preload="metadata" src="{esc(audio_url)}"><a href="{esc(audio_url)}">Download the episode audio (MP3)</a></audio>
        <p class="home-listen"><a class="home-transcript" href="{esc(transcript_href)}">Read the transcript</a><span class="home-also">Also on <span class="home-service"><a href="{APPLE}">Apple Podcasts</a> <span class="home-sep">&middot;</span></span> <span class="home-service"><a href="{SPOTIFY}">Spotify</a> <span class="home-sep">&middot;</span></span> <span class="home-service"><a href="{AMAZON}">Amazon Music</a> <span class="home-sep">&middot;</span></span> <span class="home-service"><a href="{RSS}">RSS</a></span></span></p>
      {PLAYER_END}"""


def refresh_player(html, where):
    """Replace the fenced player (or a pre-marker one) with current
    chrome, carrying the episode's own audio URL and transcript
    link verbatim."""
    pattern = (r"[ ]*" + re.escape(PLAYER_START) + r".*?"
               + re.escape(PLAYER_END))
    m = re.search(pattern, html, flags=re.S)
    if m is None:
        pattern = (r'[ ]*<audio .*?</audio>\n'
                   r'[ ]*<p class="home-listen">.*?</p>')
        m = re.search(pattern, html, flags=re.S)
    if m is None:
        raise SystemExit(f"{where}: player not found")
    src = re.search(r'<audio [^>]*src="([^"]*)"', m.group(0))
    href = re.search(r'class="home-transcript" href="([^"]*)"', m.group(0))
    if not src or not href:
        raise SystemExit(f"{where}: player lacks audio or transcript link")
    fresh = player_html(unescape(src.group(1)), unescape(href.group(1)))
    return html[:m.start()] + fresh + html[m.end():]


# ------------------------------------------------------------------ pages

# Homepage redesign (Dec 13, 2026), adapted from Pavel's ChatGPT
# mockup. The mockup is a layout and visual-language reference only:
# every editorial string below comes verbatim from a schema v6
# manifest. Weather and travel render from the structured fields
# (schema v6); the spoken prose stays in the manifest, the audio,
# and the transcript, and nothing is parsed out of it.
# About occupies the future calendar's sidebar space. Every Local
# story, Local and U.S. alike, carries its manifest summary.


def _home_source(source):
    if not source or not source.get("url"):
        return ""
    return (f'<a class="home-source home-source-inline" '
            f'href="{esc(source["url"])}">({esc_text(source["name"])})</a>')


def _home_story(story):
    credit = _home_source(story.get("source"))
    return (f'<h3>{esc_text(story["headline"])}</h3>\n'
            f'<p>{esc_text(story["summary"])}'
            + (f' {credit}' if credit else '') + '</p>')


# Department columns, set by the builder. CSS multi-column could
# balance the columns but not keep a story's top hairline off the
# top of the right column, so the split is decided here instead:
# each unit's height is estimated from its text at the reference
# desktop column width, and the contiguous split that leaves the
# columns closest in height wins, in reading order. The estimate
# is deliberately rough -- a headline can wrap a line
# either way -- so columns will be somewhat uneven on some days.
# That is the trade for dividers that are placed, not emergent:
# a hairline is written only between units in a column, never at
# a column's start. Run over the Dec 10-24 editions the splits
# are the sensible ones -- on Dec 24, the edition this was asked
# for on, exactly the split the browser had chosen -- which is
# all the accuracy the decision needs.
_DEPT_COL_PX = 328          # one column at full desktop width
_DEPT_SEP_PX = {"rule": 24, "gap": 22}   # .dept-rule / .dept-gap


def _est_lines(text, width, px, em):
    """Lines the text wraps to, greedily, at an average character
    width of `em` -- word wrap matters more than exact glyphs,
    especially for headlines."""
    char, space = px * em, px * 0.28
    lines, x = 1, 0.0
    for word in text.split():
        w = len(word) * char
        if x and x + space + w > width:
            lines, x = lines + 1, w
        else:
            x = x + space + w if x else w
    return lines


def _dept_story(story, cls, headline_rem):
    """One story unit: (html, estimated height, separator before
    it). The class and the size are the same fact twice -- the CSS
    above sets the size, the estimate needs the number -- so they
    are passed together at the call site. Body text is 15.5px Literata
    at 1.58; headlines are Archivo 700 at 1.12, wider than the
    serif they replaced. The source credit wraps with the summary, so it is
    counted with it."""
    px = headline_rem * 16
    source = story.get("source")
    credit = f' ({source["name"]})' if source and source.get("url") else ""
    height = (_est_lines(story["headline"], _DEPT_COL_PX, px, 0.56) * px * 1.12
              + 5
              + _est_lines(story["summary"] + credit,
                           _DEPT_COL_PX, 15.5, 0.48) * 15.5 * 1.58)
    return (f'<div class="dept-story {cls}">\n' + _home_story(story)
            + '\n</div>', height, "rule")


def _dept_separator(kind, join=False):
    extra = " dept-join" if join else ""
    if kind == "rule":
        return f'<hr class="dept-rule{extra}">'
    return f'<div class="dept-gap{extra}"></div>'


def _dept_columns(units):
    """Two explicit columns from units in reading order, split
    where the estimated heights come closest (a tie goes to the
    taller left column). A separator is written only between
    units in a column; the one between the columns is in the
    markup too, shown only when the columns stack on mobile."""
    if len(units) == 1:
        return units[0][0]

    def column_height(part):
        return (sum(h for _, h, _ in part)
                + sum(_DEPT_SEP_PX[k] for _, _, k in part[1:]))

    split, best = 1, None
    for k in range(1, len(units)):
        diff = abs(column_height(units[:k]) - column_height(units[k:]))
        if best is None or diff <= best:
            split, best = k, diff

    def column(part):
        pieces = [part[0][0]]
        for html, _, kind in part[1:]:
            pieces.append(_dept_separator(kind))
            pieces.append(html)
        return '<div class="dept-col">\n' + "\n".join(pieces) + '\n</div>'

    return ('<div class="dept-cols">\n' + column(units[:split]) + "\n"
            + _dept_separator(units[split][2], join=True) + "\n"
            + column(units[split:]) + '\n</div>')


def _dept_local(stories):
    """Around Whidbey under its full-width kicker: the lead story
    keeps its larger headline, in a column with the rest. A
    one-story day stays full width, as before."""
    if not stories:
        return ""
    if len(stories) == 1:
        html, _, _ = _dept_story(stories[0], "dept-local-lead dept-full",
                                 1.625)
        return html
    return _dept_columns([
        _dept_story(s, "dept-local-lead", 1.625) if i == 0
        else _dept_story(s, "dept-local", 1.1875)
        for i, s in enumerate(stories)])


def _dept_lower(us_stories, world_items):
    """The columns under the full-width U.S. News kicker: the U.S.
    stories, then World as one unit in the same flow, its kicker
    in whichever column it lands in -- at a column's top with
    nothing above it, or after a story with air instead of a
    hairline. The columns cross the department boundary, so U.S.
    News cannot be a section container without swallowing World:
    the block is a plain div headed by the U.S. h2, the stories
    are h3s under it, and World stays a section of its own. The
    heading outline is the one the old markup had; U.S. News
    stops being a landmark region."""
    items = "\n".join(f'<li>{esc_text(t)}</li>' for t in world_items)
    world = (f'<section class="dept-world" '
             f'aria-labelledby="home-world-title">\n'
             f'<h2 class="dept-kick" id="home-world-title">World News</h2>\n'
             f'<ul>\n{items}\n</ul>\n</section>')
    # Kicker and its margin, then the bullets at 15.5px inside the
    # list's 17px indent, 4px between them.
    height = (10.56 * 1.3 + 10
              + sum(_est_lines(t, _DEPT_COL_PX - 17, 15.5, 0.48) * 15.5 * 1.58
                    for t in world_items)
              + 4 * (len(world_items) - 1))
    units = [_dept_story(s, "dept-us-lead", 1.25) if i == 0
             else _dept_story(s, "dept-us", 1.125)
             for i, s in enumerate(us_stories)]
    return _dept_columns(units + [(world, height, "gap")])


def short_episode_card(ep, heading_level=3, include_year=False):
    """The short episode listing shared by Recent episodes and the
    archive. The archive adds the year to its date slug."""
    day = date_cls.fromisoformat(ep["date"])
    slug = f'{day.strftime("%A")} &middot; {day.strftime("%b %-d")}'
    if include_year:
        slug += f', {day.year}'
    h = heading_level
    parts = [
        '<article class="episode-card">',
        f'<time class="episode-date" datetime="{ep["date"]}">{slug}</time>',
        f'<h{h}><a href="/episodes/{ep["date"]}/">'
        f'{esc_text(ep["headline"])}</a></h{h}>',
    ]
    news = ep.get("roundup") or []
    if news:
        parts.append('<p class="episode-roundup">'
                     + " • ".join(esc_text(x) for x in news) + '</p>')
    feature = ep["feature"] or {}
    if feature.get("name") and feature.get("headline"):
        parts.append(
            '<div class="episode-feature">'
            f'<p class="episode-feature-label">{esc_text(feature["name"])}</p>'
            f'<h{h + 1}>{esc_text(feature["headline"])}</h{h + 1}></div>')
    parts.append('</article>')
    return "\n".join(parts)

# Structured weather/travel (schema v6). The icons are Pavel's settled
# hand-drawn 24x24 set (navy, 1.6 stroke, round caps), inlined so a
# frozen page needs no asset that could later change under it; the
# condition and route ids in the manifest are the only authored
# choice. Route names, icons, and order are this fixed table, never
# authored -- people learn their row.
WT_ICONS = {
    'sun': '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.7v2.6m0 13.4v2.6M2.7 12h2.6m13.4 0h2.6M5.4 5.4l1.8 1.8m9.6 9.6 1.8 1.8m0-13.2-1.8 1.8m-9.6 9.6-1.8 1.8"/>',
    'partly-cloudy': '<path d="M6.01 11.42A4.2 4.2 0 0 1 13.30 8.36M3.50 11.20L0.90 11.20M5.46 6.46L3.62 4.62M10.20 4.50L10.20 1.90M14.94 6.46L16.78 4.62"/><g transform="translate(2.2,5.2) scale(0.92) translate(24.282,0) scale(-1,1)" stroke-width="1.739"><path d="M6 17h12a4 4 0 1 0-2-7.5A5.4 5.4 0 0 0 5.7 10 3.5 3.5 0 0 0 6 17Z"/></g>',
    'cloud': '<path d="M6 17h12a4 4 0 1 0-2-7.5A5.4 5.4 0 0 0 5.7 10 3.5 3.5 0 0 0 6 17Z"/>',
    'fog': '<path d="M5 6.8h11M3.2 10.4h8.8m2.5 0h5.5M6.8 14h14M4.5 17.6h7m2.5 0h3"/>',
    'showers': '<path d="M6.07 9.13A4.2 4.2 0 0 1 11.40 6.64M3.30 10.60L0.70 10.60M5.26 5.86L3.42 4.02M10.00 3.90L10.00 1.30M14.74 5.86L16.58 4.02"/><g transform="translate(2.0,3.0) scale(0.92) translate(24.282,0) scale(-1,1)" stroke-width="1.739"><path d="M17 17h1a4 4 0 1 0-2-7.5A5.4 5.4 0 0 0 5.7 10 3.5 3.5 0 0 0 6 17h1"/></g><path d="M11 19.3l-1.4 2.8M16 19.3l-1.4 2.8"/>',
    'rain': '<path d="M6 15H5a3.5 3.5 0 0 1-.3-7 5.3 5.3 0 0 1 10-1.6 4.3 4.3 0 1 1 3.5 8.6h-1"/><path d="M9 15l-2 4M13 15l-2 4M16.5 16l-2 4"/>',
    'wind': '<path d="M3 8h9.2a2.7 2.7 0 1 0-2.7-2.7M3 12.5h14.6a2.7 2.7 0 1 1-2.7 2.7M3 17h8.5"/>',
    'snow': '<path d="M6 13.5H5a3.5 3.5 0 0 1-.3-7 5.3 5.3 0 0 1 10-1.6A4.64 4.64 0 0 1 19.7 12.5"/><path stroke-width="1.15" d="M13.40 12.20L13.40 7.50M13.40 9.38L12.00 8.12M13.40 9.38L14.80 8.12M13.40 12.20L17.47 9.85M15.84 10.79L16.23 8.95M15.84 10.79L17.63 11.37M13.40 12.20L17.47 14.55M15.84 13.61L17.63 13.03M15.84 13.61L16.23 15.45M13.40 12.20L13.40 16.90M13.40 15.02L14.80 16.28M13.40 15.02L12.00 16.28M13.40 12.20L9.33 14.55M10.96 13.61L10.57 15.45M10.96 13.61L9.17 13.03M13.40 12.20L9.33 9.85M10.96 10.79L9.17 11.37M10.96 10.79L10.57 8.95"/><path stroke-width="1.3" d="M6.80 16.70L6.80 20.70M5.07 17.70L8.53 19.70M8.53 17.70L5.07 19.70M15.50 19.10L15.50 22.50M14.03 19.95L16.97 21.65M16.97 19.95L14.03 21.65"/>',
    'wintry-mix': '<path d="M6 15H5a3.5 3.5 0 0 1-.3-7 5.3 5.3 0 0 1 10-1.6 4.3 4.3 0 1 1 3.5 8.6h-1"/><path d="M8.2 16.5l-1.6 3.2M17.4 16.5l-1.6 3.2"/><path stroke-width="1.3" d="M11.85 16.2v5M9.65 17.5l4.4 2.4M14.05 17.5l-4.4 2.4"/>',
    'thunderstorm': '<path d="M6 15H5a3.5 3.5 0 0 1-.3-7 5.3 5.3 0 0 1 10-1.6 4.3 4.3 0 1 1 3.5 8.6h-1"/><path d="M13 14.5l-3.2 4.6h2.7l-1.3 3.4 3.8-5h-2.8l1.6-3Z"/>',
    'ferry': '<path d="M5 13V8h14v5M8 8V5h8v3M5 19l-3-5 10-3 10 3-3 5M2 22c2 0 2-1 4-1s2 1 4 1 2-1 4-1 2 1 4 1 2-1 4-1"/>',
    'sounder': '<path d="M5.7 17.4V7Q5.7 3.3 9 3h6Q18.3 3.3 18.3 7v10.4Q18.3 19 16.8 19H7.2Q5.7 19 5.7 17.4z"/> <path d="M5.7 8.8 9 7.8h6l3.3 1"/> <path d="M9.9 3v4.8M14.1 3v4.8"/> <circle cx="10.9" cy="10.2" r="0.8" fill="#13305b" stroke="none"/><circle cx="13.1" cy="10.2" r="0.8" fill="#13305b" stroke="none"/><circle cx="8.6" cy="13.7" r="0.8" fill="#13305b" stroke="none"/><circle cx="15.4" cy="13.7" r="0.8" fill="#13305b" stroke="none"/> <path d="M8.8 19 7 22.2M15.2 19l1.8 3.2"/>',
    'light-rail': '<path stroke-width="1.15" d="M8.7 1.8h6.6M10 1.8l4 3.4M14 1.8l-4 3.4"/> <path d="M6 17.8V9.6Q6 5.2 10 5.2h4Q18 5.2 18 9.6v8.2Q18 19 16.6 19H7.4Q6 19 6 17.8z"/> <path d="M6 11.6q6 1.8 12 0"/> <circle cx="8.8" cy="16.2" r="0.8" fill="#13305b" stroke="none"/><circle cx="15.2" cy="16.2" r="0.8" fill="#13305b" stroke="none"/> <path d="M8.8 19 7 22.2M15.2 19l1.8 3.2"/>',
    'road': '<path d="M8 3 4 21m12-18 4 18m-8-18v3m0 4v4m0 4v3"/>',
}
WT_ROUTES = (
    ("clinton-mukilteo", "Clinton\u2013Mukilteo", "ferry"),
    ("coupeville-port-townsend", "Coupeville\u2013Port Townsend", "ferry"),
    ("sounder-n", "Sounder N Line", "sounder"),
    ("light-rail-lynnwood", "Light rail from Lynnwood", "light-rail"),
    ("i5", "I-5", "road"),
    ("i405", "I-405", "road"),
)
# AP month abbreviations, for the weather and travel kickers' date.
WT_MONTHS = ("Jan.", "Feb.", "March", "April", "May", "June", "July",
             "Aug.", "Sept.", "Oct.", "Nov.", "Dec.")


def _wt_icon(name, size):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" '
            f'fill="none" stroke="#13305b" stroke-width="1.6" '
            f'stroke-linecap="round" stroke-linejoin="round" '
            f'aria-hidden="true">{WT_ICONS[name]}</svg>')


def _wt_when(day):
    return f'{day.strftime("%A")}, {WT_MONTHS[day.month - 1]} {day.day}'


def _weather_box(ep):
    w = ep["weather_structured"]
    day = date_cls.fromisoformat(ep["date"])
    # Weekday in every column, never "Today": the homepage freezes at
    # publish and Friday's box sits there all weekend. .wt-dow
    # uppercases, so all three read WED THU FRI alike.
    columns = [(day.strftime("%a"), w)]
    columns += [(date_cls.fromisoformat(o["date"]).strftime("%a"), o)
                for o in w["outlook"]]
    days = "".join(
        f'<div class="wt-day"><div class="wt-dow">{dow}</div>'
        f'{_wt_icon(d["condition"], 38)}'
        f'<div class="wt-hi">{d["highF"]}\u00b0</div>'
        f'<div class="wt-lo">{d["lowF"]}\u00b0</div>'
        f'<div class="wt-cond">{esc_text(d["label"])}</div></div>'
        for dow, d in columns)
    hazard = ""
    if w["hazard"]:
        hazard = (f'\n            <p class="wt-haz">'
                  f'<b>{esc_text(w["hazard"]["label"])}</b> \u00b7 '
                  f'{esc_text(w["hazard"]["detail"])}</p>')
    return f"""
          <section class="home-weather wt-weather" aria-labelledby="home-weather-title">
            <h2 class="wt-kick" id="home-weather-title">Island weather <span>\u00b7 {_wt_when(day)}</span></h2>
            <div class="wt-days">{days}</div>
            <p class="wt-sum">{esc_text(w["summary"])}</p>{hazard}
          </section>"""


def _travel_box(ep):
    day = date_cls.fromisoformat(ep["date"])
    when = _wt_when(day)
    by_id = {r["id"]: r for r in ep["travel_structured"]["routes"]}
    rows = []
    for rid, name, icon in WT_ROUTES:
        r = by_id[rid]
        if r["status"] in ("clear", "no-data"):
            # No data says so, in the same receding slot: an unchecked
            # route is never dressed as clear.
            word = "Clear" if r["status"] == "clear" else "No data"
            tail = f'<span class="wt-ok">{word}</span>'
            detail = ""
        else:
            tail = ""
            color = "wt-amb" if r["status"] == "warning" else "wt-red"
            detail = (f'<div class="wt-det"><b class="{color}">'
                      f'{esc_text(r["label"])}</b> \u00b7 '
                      f'{esc_text(r["detail"])}</div>')
        rows.append(
            f'<div class="wt-route"><span class="wt-ti">'
            f'{_wt_icon(icon, 22)}</span><span class="wt-rn">'
            f'<span class="wt-name">{name}</span>{detail}</span>{tail}</div>')
    return f"""
          <section class="home-travel wt-travel" aria-labelledby="home-travel-title">
            <h2 class="wt-kick" id="home-travel-title">Travel <span>\u00b7 {when}</span></h2>
            {''.join(rows)}
          </section>"""


def render_edition(ep, latest=False, transcript_href=None, tail_html=""):
    """One edition in the redesign layout, at full parity on the
    homepage (the latest edition, plus About and Recent episodes)
    and the episode pages (previous editions, plus the credits at
    the end, chapters, and transcript)."""
    top = ep["top_story_full"]
    feature = ep["feature"] or {}
    feature_html = ""
    if feature.get("name") and feature.get("text"):
        credit = _home_source(feature.get("source"))
        feature_html = f"""
          <section class="home-feature" aria-labelledby="home-feature-title">
            <p class="home-label">{esc_text(feature["name"])}</p>
            <h2 id="home-feature-title">{esc_text(feature.get("headline") or feature["name"])}</h2>
            <p>{esc_text(feature["text"])}{' ' + credit if credit else ''}</p>
          </section>"""
    # The structured boxes replace the prose sidebar boxes in the
    # same sidebar slot, homepage and episode page alike; the prose
    # itself is untouched in the audio and transcript.
    sidebar = [_weather_box(ep), _travel_box(ep)]
    if ep["weather"] is None or ep["travel"] is None:
        warn(f"edition conditions: missing Weather/Travel field in "
             f"{ep['date']} manifest")
    if ep["coming_up"]:
        sidebar.append(f"""
          <section class="home-sidebar-note" aria-labelledby="home-coming-title">
            <h2 id="home-coming-title">Coming up on Whidbey</h2>
            <p>{esc_text(ep["coming_up"])}</p>
          </section>""")
    if ep["almanac"]:
        sidebar.append(f"""
          <section class="home-sidebar-note" aria-labelledby="home-almanac-title">
            <h2 id="home-almanac-title">Skies and Tides</h2>
            <p>{esc_text(ep["almanac"])}</p>
          </section>""")
    if latest:
        sidebar.append(f"\n          {ABOUT_PLACEHOLDER}")
    top_credit = _home_source(top.get("source"))
    label = ('<span class="home-label">Latest edition</span>'
             if latest else "")
    runtime = ("" if latest else
               f'<span class="home-sep">&middot;</span>'
               f'<span>{runtime_text(ep["duration"])}</span>')
    return f"""    <div class="home-edition">{label}<time datetime="{ep["date"]}">{long_date(ep["date"])}</time><span class="home-sep">&middot;</span><span>Episode {ep["episode"]}</span>{runtime}</div>
    <div class="home-grid">
      <section class="home-lead" aria-labelledby="edition-title">
        <p class="home-label">Top story</p>
        <h1 id="edition-title">{esc_text(top["headline"])}</h1>
        <p class="home-dek">{esc_text(top["summary"])}{' ' + top_credit if top_credit else ''}</p>
{player_html(ep["audio_url"], transcript_href)}{feature_html}
      </section>
      <div class="home-sidebar">{''.join(sidebar)}
      </div>
      <div class="home-more">
        <section class="dept" aria-labelledby="home-local-title">
          <h2 class="dept-kick" id="home-local-title">Around Whidbey</h2>
{_dept_local(ep["local_stories"])}
        </section>
        <div class="dept dept-lower">
          <h2 class="dept-kick" id="home-us-title">U.S. News</h2>
{_dept_lower(ep["us_stories"], ep["world_stories"])}
        </div>{tail_html}
      </div>
    </div>"""


def footer(back_link=False):
    """The site footer, shared by every page. The copyright claims
    the paper, not the news: site and artwork design are Pavel's;
    the episodes are AI-compiled from published sources. Year is
    the build year and rolls at a rewrap: the footer is chrome.
    Episode pages add the back link."""
    back = ('<p><a href="/#episodes">Back to recent episodes</a></p>\n      '
            if back_link else "")
    return f"""  <footer class="footer">
    <div class="wrap">
      {back}<p>Langley &middot; Clinton &middot; Freeland &middot; Coupeville</p>
      <p>AI-compiled from published sources. Corrections and news tips: <a href="mailto:southwhidbeysunrise@gmail.com">southwhidbeysunrise@gmail.com</a></p>
      <p>&copy; {date_cls.today().year} Pavel Soukenik &mdash; site and artwork design</p>
    </div>
  </footer>"""


def about_section():
    paras = "\n            ".join(
        f"<p>{esc_text(p)}</p>" for p in ABOUT_PARAGRAPHS)
    return f"""<section class="home-about" id="about" aria-labelledby="about-title">
            <h2 id="about-title">About</h2>
            {paras}
          </section>"""


def render_home(listings):
    latest = listings[0]
    recent = "\n".join(short_episode_card(ep) for ep in listings[1:5])
    tail = f"""
        <section class="home-recent" id="episodes" aria-labelledby="recent-title">
          <h2 id="recent-title">Recent episodes</h2>
          <div class="episode-list">
{recent}
          </div>
          <p class="home-all"><a href="/episodes/">All episodes</a></p>
        </section>"""
    path = os.path.join(EP_ROOT, latest["date"], "edition.html")
    with open(path, encoding="utf-8") as fh:
        edition = fh.read()
    if edition.count(RECENT_PLACEHOLDER) != 1:
        raise SystemExit(f"{path}: expected one {RECENT_PLACEHOLDER}")
    edition = edition.replace(RECENT_PLACEHOLDER, tail.lstrip("\n "), 1)
    if edition.count(ABOUT_PLACEHOLDER) != 1:
        raise SystemExit(f"{path}: expected one {ABOUT_PLACEHOLDER}")
    edition = edition.replace(ABOUT_PLACEHOLDER, about_section(), 1)
    return f"""{head("South Whidbey Sunrise", "South Whidbey Sunrise, a weekday morning newscast for the south end of Whidbey Island.")}
{masthead("home")}
  <main id="main" class="wrap home" tabindex="-1">
{edition}  </main>

{footer()}
</body>
</html>
"""


def render_archive(listings):
    items = "\n".join(short_episode_card(ep, heading_level=2, include_year=True)
                    for ep in listings)
    return f"""{head("Episodes | South Whidbey Sunrise", "Every episode of South Whidbey Sunrise, a weekday morning newscast for the south end of Whidbey Island.", path="/episodes/")}
{masthead("episodes")}
  <main id="main" class="wrap" tabindex="-1">
    <div class="lead">
      <p class="kicker">Archive</p>
      <h1 id="archive-title">Episodes</h1>
    </div>
    <div class="archive-listing">
      <div class="episode-list">
{items}
      </div>
    </div>
  </main>

{footer()}
</body>
</html>
"""


def episode_nav(newer, older):
    """Previous/next links, the one part of a saved page assembly
    owns: a page cannot know its successor on the day it is printed."""
    links = []
    if older is not None:
        links.append(
            f'<a href="/episodes/{older["date"]}/">&larr; Episode '
            f'{older["episode"]} &middot; {long_date(older["date"])}</a>')
    if newer is not None:
        links.append(
            f'<a href="/episodes/{newer["date"]}/">Episode '
            f'{newer["episode"]} &middot; {long_date(newer["date"])} &rarr;</a>')
    if not links:
        return ""
    return ('\n      <nav class="episode-nav" aria-label="More episodes">\n        '
            + "\n        ".join(links) + "\n      </nav>")


# The site's first JavaScript, and all of it: a chapter's play
# button seeks the in-page player to the chapter start, so listening
# and reading stay on one page. Without it the chapter names still
# jump to the text. The player may be offscreen on mobile; accepted
# (Pavel, Dec 29, 2026) over a sticky player.
CHAPTER_PLAY_SCRIPT = """  <script>
    const player = document.querySelector("audio");
    document.querySelectorAll(".chapter-play").forEach((b) => {
      b.addEventListener("click", () => {
        const start = Number(b.dataset.start);
        if (player.readyState === 0) {
          player.addEventListener("loadedmetadata",
            () => { player.currentTime = start; }, { once: true });
        } else {
          player.currentTime = start;
        }
        player.play();
      });
    });
  </script>"""


def render_episode_page(ep):
    # A previous edition in the homepage layout: weather, travel,
    # Coming up and the Almanac reinstated, every summary, and the
    # standing credits quietly at the end of the edition summary.
    credits = (f'\n        <p class="edition-credits">'
               f'{esc_text(WEBSITE_CREDITS)}</p>')
    edition = render_edition(
        ep, transcript_href="#transcript-title", tail_html=credits)
    # Speaker names come from the cues: one cue per spoken paragraph,
    # in chapter order, so attribution is a zip, never a guess. If
    # the two structures ever diverge, refuse to print rather than
    # misattribute a paragraph.
    spoken = [p for c in ep["chapters"] for p in c["paragraphs"]]
    if [q["text"] for q in ep["cues"]] != spoken:
        raise SystemExit(
            f"{ep['date']}: cues and chapter paragraphs diverge "
            f"({len(ep['cues'])} cues, {len(spoken)} paragraphs); "
            "refusing to attribute speakers")
    cues = iter(ep["cues"])
    rail = ""
    sections = ""
    for c in ep["chapters"]:
        slug = slugify(c["name"])
        rail += (f'\n            <li class="chapter-row">'
                 f'<button class="chapter-play" type="button" '
                 f'data-start="{c["start"]}" '
                 f'aria-label="Play from {esc(c["name"])}">'
                 f'<span aria-hidden="true">&#9654;</span></button>'
                 f'<time datetime="{iso_dur(c["start"])}">{mmss(c["start"])}</time>'
                 f'<a href="#{slug}">{esc_text(c["name"])}</a></li>')
        # A subtle name where the speaker changes, a la Apple; each
        # chapter names its first speaker even when the same voice
        # carries over, because a chapter is where a reader lands.
        # No timestamps in the text flow: the rail carries the times.
        blocks = []
        speaker = None
        for p in c["paragraphs"]:
            cue = next(cues)
            if cue["speaker"] != speaker:
                speaker = cue["speaker"]
                blocks.append(f'<p class="speaker">{esc_text(speaker)}</p>')
            blocks.append(f"<p>{esc_text(p)}</p>")
        paras = "\n            ".join(blocks)
        sections += f"""
          <section id="{slug}" aria-labelledby="{slug}-title" tabindex="-1">
            <h3 id="{slug}-title">{esc_text(c["name"])}</h3>
            {paras}
          </section>"""
    nav = NAV_START + NAV_END
    summary = ep["meta_summary"]
    if len(summary) > 200:
        summary = summary[:197].rsplit(" ", 1)[0] + "..."
    content = f"""  <main id="main" class="wrap home" tabindex="-1">
    <article aria-labelledby="edition-title">
{edition}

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
  </main>"""
    return episode_page(ep["date"], summary, content)


def episode_page(date, summary, content):
    """Current chrome around one edition's content. The one shape
    a fresh render and a rewrap share, so they cannot drift.
    Titles are chrome: date | South Whidbey Sunrise, everywhere."""
    tab_title = f"{long_date(date)} | South Whidbey Sunrise"
    return f"""{head(tab_title, summary, path=f"/episodes/{date}/", og_type="article")}
{masthead("episode")}
{CONTENT_START}
{content}
{CONTENT_END}
{footer(back_link=True)}
{CHAPTER_PLAY_SCRIPT}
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
    """The VTT formatted from the manifest cues and nothing else: one
    cue per spoken paragraph, timed on the production machine from the
    measured turns, a <v Name> voice tag on every cue. The emitter's
    copy of this function is the same formatting, so the staged and
    rendered transcripts agree byte for byte."""
    def vtt_escape(text):
        return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;"))
    out = ["WEBVTT", ""]
    for c in ep["cues"]:
        out.append(f"{vtt_ts(c['startSeconds'])} --> "
                   f"{vtt_ts(c['endSeconds'])}")
        out.append(f"<v {vtt_escape(c['speaker'])}>"
                   f"{vtt_escape(c['text'])}")
        out.append("")
    return "\n".join(out)


# -------------------------------------------------------------------- main

def write(rel_path, content):
    path = os.path.join(OUT, rel_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
    print(f"wrote {rel_path} ({len(content.encode('utf-8'))} bytes)")


def render_episode(date):
    ep = load_episode(date)
    write(f"episodes/{date}/index.html", render_episode_page(ep))
    edition = render_edition(
        ep, latest=True,
        transcript_href=f"/episodes/{date}/#transcript-title",
        tail_html="\n        " + RECENT_PLACEHOLDER)
    write(f"episodes/{date}/edition.html", edition + "\n")
    write(f"episodes/{date}/listing.json",
          json.dumps(listing_record(ep), ensure_ascii=False, indent=2) + "\n")
    write(f"episodes/{date}/transcript.txt", render_transcript_txt(ep))
    write(f"episodes/{date}/transcript.vtt", render_transcript_vtt(ep))


def assemble():
    listings = load_listings()  # newest first
    write("index.html", render_home(listings))
    write("episodes/index.html", render_archive(listings))
    by_date_asc = sorted(listings, key=lambda e: e["date"])
    for i, ep in enumerate(by_date_asc):
        older = by_date_asc[i - 1] if i > 0 else None
        newer = by_date_asc[i + 1] if i + 1 < len(by_date_asc) else None
        path = os.path.join(EP_ROOT, ep["date"], "index.html")
        with open(path, encoding="utf-8") as fh:
            page = fh.read()
        updated, n = re.subn(
            re.escape(NAV_START) + ".*?" + re.escape(NAV_END),
            lambda m: NAV_START + episode_nav(newer, older) + NAV_END,
            page, count=1, flags=re.S)
        if n != 1:
            raise SystemExit(f"{path}: episode-nav markers not found")
        if updated != page:
            write(f"episodes/{ep['date']}/index.html", updated)
    write("styles.css", PROTO_CSS.rstrip("\n") + "\n" + APPEND_CSS)
    print(f"episodes assembled: {len(listings)}")


def rewrap():
    """Rebuild chrome around every saved episode; the news between
    the markers is byte-untouched apart from the fenced player.
    Pre-marker pages are recognized by their <main>, which every
    era shares, and gain markers in the same pass. Edition
    fragments get the same player, and any baked About becomes
    the placeholder assembly injects."""
    for ep in load_listings():
        date = ep["date"]
        path = os.path.join(EP_ROOT, date, "index.html")
        with open(path, encoding="utf-8") as fh:
            page = fh.read()
        desc = re.search(r'<meta name="description" content="(.*?)">', page)
        m = re.search(re.escape(CONTENT_START) + r"\n(.*)\n"
                      + re.escape(CONTENT_END), page, flags=re.S)
        if m is None:
            m = re.search(r"(  <main .*?</main>)", page, flags=re.S)
        if not desc or m is None:
            raise SystemExit(f"{path}: description or content not found")
        content = refresh_player(m.group(1), path)
        updated = episode_page(date, unescape(desc.group(1)), content)
        if updated != page:
            write(f"episodes/{date}/index.html", updated)
        path = os.path.join(EP_ROOT, date, "edition.html")
        with open(path, encoding="utf-8") as fh:
            edition = fh.read()
        updated = refresh_player(edition, path)
        updated = re.sub(
            r'<section class="home-about".*?</section>',
            ABOUT_PLACEHOLDER, updated, flags=re.S)
        if updated.count(ABOUT_PLACEHOLDER) != 1:
            raise SystemExit(f"{path}: expected one {ABOUT_PLACEHOLDER}")
        if updated != edition:
            write(f"episodes/{date}/edition.html", updated)
    assemble()


def main(argv):
    if len(argv) == 3 and argv[1] == "--render":
        render_episode(argv[2])
    elif argv[1:] == ["--rewrap"]:
        rewrap()
    elif len(argv) == 1:
        assemble()
    else:
        raise SystemExit(__doc__)
    if WARNINGS:
        print(f"{len(WARNINGS)} warning(s) — see above")


if __name__ == "__main__":
    main(sys.argv)
