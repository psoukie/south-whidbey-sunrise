"""Canonical plain-text episode description, rendered from structured data.

Schema v4 manifests store episode content once.  The feed builder uses
this module for RSS descriptions; production copies this file verbatim
to its tools directory (the same mirror rule as the schema) and uses it
for the MP3 ID3 Comment.  Credits are show-level configuration, passed
in by the caller, never repeated in an episode manifest.
"""


def content_lines(episode):
    """Labeled editorial lines in rundown order, one story per line."""
    lines = [f"Top Story: {episode['topStory']['summary']}"]
    if episode.get("weather"):
        lines.append(f"Weather: {episode['weather']}")
    headlines = episode["headlines"]
    lines.extend(f"Local: {story['summary']}" for story in headlines["local"])
    lines.extend(f"U.S.: {story['summary']}" for story in headlines["us"])
    lines.extend(f"World: {item}" for item in headlines["world"])
    if episode.get("comingUp"):
        lines.append(f"Coming up on Whidbey: {episode['comingUp']}")
    if episode.get("travel"):
        lines.append(f"Travel: {episode['travel']}")
    feature = episode.get("feature")
    if feature:
        lines.append(f"{feature['name']}: {feature['text']}")
    if episode.get("almanac"):
        lines.append(f"Almanac: {episode['almanac']}")
    return lines


def first_content_line(episode):
    return content_lines(episode)[0]


def render_description(episode, credits):
    """Credits, editorial lines, and the structured chapter TOC."""
    text = credits + "\n\n" + "\n".join(content_lines(episode))
    chapters = episode.get("chapters") or []
    if chapters:
        text += "\n\n" + "\n".join(
            f"{chapter['start']} {chapter['title']}" for chapter in chapters)
    return text
