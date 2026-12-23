# Structured weather/travel — manifest design (parked, Dec 23, 2026)

Design only. Nothing here is in schema v5, the bible, the emitter, or the site
builder. `weatherStructured` / `travelStructured` are the names v5 already
reserves for a future deliberate schema version, so the mock uses them.
Example: `manifest-mock.json` (invented values). Renderer prototype:
`render_preview.py` → `preview/index.html`.

## Principles

- Prose stays. `weather` and `travel` text fields remain the record for audio,
  description, and transcript. Structured fields are a display view of the
  same researched facts, never a second source of truth — if they ever
  disagree, the prose was right and the structured copy was the bug.
- The LLM supplies judgment (condition, summary wording, status); scripts
  derive everything derivable: icon from `condition`/`mode`, weekday from
  `date`, degrees and separators, route order and names from a fixed table.
  In a real schema the route `name`/`mode` below would live in that table,
  keyed by `id`; they are spelled out in the mock only so it reads standalone.
- No field exists for a thing the layout does not show. No precipitation
  percentage field: it lives in `summary` wording, as in the mockup.

## weatherStructured

| Field | Type | Notes |
|---|---|---|
| `condition` | enum | `sun`, `partly-cloudy`, `cloud`, `fog`, `showers`, `rain`, `wind`, `snow`, `wintry-mix`, `thunderstorm` — exactly the settled icon set. Drizzle → `showers`; ice/frost is summary text, not a condition. |
| `highF`, `lowF` | int | Today high, tonight low. |
| `summary` | string | One short line, web wording (may differ from spoken). |
| `hazard` | `{label, detail}` or null | Real hazards only (windstorm, flood watch). Rendered as a red label line under the summary. |
| `outlook` | exactly 2 × `{date, condition, highF, label}` | Tomorrow and the day after, matching the bible's two-day outlook. `label` is the short generalization. |

## travelStructured

| Field | Type | Notes |
|---|---|---|
| `asOf` | string | Snapshot wording, e.g. "From the Dec. 23 morning briefing". Builder could derive this from the episode date — open question, derivation preferred. |
| `routes` | list, fixed ids in fixed order | `clinton-mukilteo`, `coupeville-port-townsend`, `sounder-n`, `i5`, `i405` — the bible's actual beat. Pavel's mockup also showed SR 520; the bible does not check it, so the mock omits it. Adding it is a coverage decision, not a layout one. |
| `status` | `clear` / `advisory` / `alert` | Drives color only (ink / amber / red). |
| `statusLabel` | string or null | Required when not clear ("Scheduled closure"); null when clear. |
| `detail` | string | Short specifics, or the clear wording. Clear wording varies by route in the mockup ("No alert posted" vs "No disruption reported") — a real table can hold each route's default so the LLM only writes detail when something is wrong. |

## Layout (preview)

Pavel's homepage mockup structure (`homepage-redesign/sunrise-homepage-handoff`)
inside the live boxes: weather pale-gold with gold rule, travel mist with
water rule. Today icon 42px, serif temps, summary, hairline, two outlook
columns at 20px. Routes as a definition list, 17px icon in the gutter,
amber/red status labels. Icons inline SVG (final set), `aria-hidden`, text
carries the meaning.

Three states in the preview: ordinary (rain + advisory + closure), quiet
(sun, everything clear), rough (snow, hazard line, ferry alert). The quiet
state is the one to judge hardest — five "nothing wrong" rows may want
collapsing, and that is Pavel's call, not made here.

## Open questions for resume

1. Quiet days: all five routes listed, or disrupted routes plus one
   "everything else clear" line?
2. `asOf` derived from episode date (preferred) or written?
3. SR 520 in the beat or not?
4. Where structured data is authored in production (headlines.md lines vs a
   separate structured input) and how the emitter validates enums/ids —
   deliberately untouched here; that is the production-integration step.
5. Episode pages too, or homepage sidebar only? (Frozen outputs: only
   episodes published after the schema version would carry it.)
