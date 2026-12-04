"""Links from one note to another (NOTES-33), inside format "nexnotes-doc 1" without a node, mark or attribute of
their own.

A note link is the mark ``link`` whose ``href`` is the note's address in the web with a marker in the fragment::

    https://notes.example.com/notes/<note id>#nexnotes-note
    https://notes.example.com/notes/<note id>#nexnotes-note=<anchor>

the second one leading to a heading of that note (its anchor as ``anchors.py`` makes it). Recognised by the marker and
the id, never by the host (EC-2): a link set under the address at home is one under the public address too. Every
reader of format 1 knows such a link as an address; a click there opens the note in the browser (EC-1).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import schema as s

#: The id of a note: a UUID as the server and the browser make it, or 16 to 32 characters of base64url as the iPhone
#: app makes it (its notes keep that id on the server too).
NOTE_ID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[A-Za-z0-9_-]{16,32}"
#: The marker in the fragment that makes an address a note link.
MARKER = "nexnotes-note"
_NOTE_LINK = re.compile(
    r"^(https?://[^/\s]+)/notes/(" + NOTE_ID + r")"
    r"#" + MARKER + r"(?:=([^\s#]{1,200}))?$")
#: What stands between a note's title and a heading's text in the text of a link to that heading.
SEPARATOR = " › "


def _parts(href: Any) -> tuple[str, str, str | None] | None:
    if not isinstance(href, str):
        return None
    found = _NOTE_LINK.match(href.strip())
    if not found:
        return None
    anchor = found.group(3)
    if anchor is not None and any(unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp", "Zs") for ch in anchor):
        return None
    return found.group(1), found.group(2), anchor


def note_link(href: Any) -> tuple[str, str | None] | None:
    """The note id and the anchor (``None`` without one) a note link leads to, or ``None`` for any other target."""
    parts = _parts(href)
    return None if parts is None else (parts[1], parts[2])


def note_href(href: str, target_id: str, anchor: str | None) -> str:
    """``href`` (a note link) leading to ``target_id`` and ``anchor`` instead, on the same origin."""
    parts = _parts(href)
    origin = parts[0] if parts is not None else ""
    return f"{origin}/notes/{target_id}#{MARKER}" + (f"={anchor}" if anchor else "")


@dataclass(frozen=True)
class Found:
    """One note link in a document: where it leads and the text it runs over."""

    target_id: str
    anchor: str | None
    text: str


def _strip_overlap(name: str) -> str:
    return name.split("--", 1)[0]


def _link_href(marks: Any) -> Any:
    for mark in marks or []:
        if isinstance(mark, dict) and mark.get("type") == s.LINK:
            return (mark.get("attrs") or {}).get("href")
    return None


def note_links_in(document: dict[str, Any]) -> list[Found]:
    """Every note link of a document (ProseMirror JSON) in text order. One link over several text nodes (bold in the
    middle) is one, as the editor counts it; code blocks hold none."""
    out: list[Found] = []

    def inline(content: list[Any]) -> None:
        last_href: str | None = None
        for node in content:
            if not isinstance(node, dict) or node.get("type") != s.TEXT:
                last_href = None
                continue
            href = _link_href(node.get("marks"))
            target = note_link(href)
            if target is None:
                last_href = None
                continue
            if last_href == href and out:
                previous = out[-1]
                out[-1] = Found(previous.target_id, previous.anchor, previous.text + str(node.get("text") or ""))
            else:
                out.append(Found(target[0], target[1], str(node.get("text") or "")))
            last_href = href

    def walk(node: dict[str, Any]) -> None:
        for child in node.get("content") or []:
            if not isinstance(child, dict) or child.get("type") == s.CODE_BLOCK:
                continue
            if child.get("type") in s.TEXTBLOCKS:
                inline(child.get("content") or [])
            else:
                walk(child)

    if isinstance(document, dict):
        walk(document)
    return out


# --- Changing links in a document -----------------------------------------------------------------------------------

#: Asked for every note link with its href and its text; answers the new href (``None``: as it is) and the new text
#: (``None``: as it is), or ``None`` for no change at all.
Decide = Callable[[str, str], tuple[str | None, str | None] | None]


def relinked(document: Any, href_of: Callable[[str], str | None]) -> Any:
    """A copy of the document (ProseMirror JSON) with the target of every note link that ``href_of`` answers for
    replaced (an export, a copy of a folder)."""
    if isinstance(document, list):
        return [relinked(child, href_of) for child in document]
    if not isinstance(document, dict):
        return document
    out = {key: relinked(value, href_of) for key, value in document.items() if key != "marks"}
    if "marks" in document:
        marks = []
        for mark in document.get("marks") or []:
            if isinstance(mark, dict) and mark.get("type") == s.LINK:
                href = (mark.get("attrs") or {}).get("href")
                if note_link(href) is not None:
                    wanted = href_of(href)
                    if wanted is not None:
                        mark = {**mark, "attrs": {**(mark.get("attrs") or {}), "href": wanted}}
            marks.append(mark)
        out["marks"] = marks
    return out


def _u8(text: str) -> int:
    return len(text.encode("utf-8"))


def _link_of(attributes: dict[str, Any] | None) -> tuple[str, dict[str, Any]] | None:
    for name, value in (attributes or {}).items():
        if _strip_overlap(name) == s.LINK and isinstance(value, dict):
            return name, value
    return None


def _rewrite_text(text: Any, decide: Decide) -> int:
    """Changes the note links of one run of text (an ``XmlText``) as ``decide`` says; returns how many changed."""
    chunks = [(chunk, attributes) for chunk, attributes in text.diff()]
    if any(not isinstance(chunk, str) for chunk, _ in chunks):
        return 0
    # Runs of one link: neighbouring chunks with the same link target (bold in the middle is one link).
    runs: list[tuple[int, int, str, dict[str, Any], list[tuple[str, dict[str, Any]]]]] = []
    at = 0
    for chunk, attributes in chunks:
        found = _link_of(attributes)
        href = found[1].get("href") if found else None
        if found and note_link(href) is not None:
            last = runs[-1] if runs else None
            if last is not None and last[1] == at and last[3].get("href") == href:
                runs[-1] = (last[0], at + len(chunk), last[2], last[3], [*last[4], (chunk, attributes or {})])
            else:
                runs.append((at, at + len(chunk), found[0], found[1], [(chunk, attributes or {})]))
        at += len(chunk)
    if not runs:
        return 0
    original = "".join(chunk for chunk, _ in chunks)
    changed = 0
    for start, end, name, value, parts in reversed(runs):
        old_text = original[start:end]
        answer = decide(str(value.get("href")), old_text)
        if answer is None:
            continue
        new_href, new_text = answer
        if (new_href is None or new_href == value.get("href")) and (new_text is None or new_text == old_text):
            continue
        link = {**value, "href": new_href} if new_href else dict(value)
        if new_text is not None and new_text != old_text:
            # Only what differs changes: a caret of someone typing in the link keeps its place.
            same_start = 0
            while (same_start < min(len(old_text), len(new_text))
                   and old_text[same_start] == new_text[same_start]):
                same_start += 1
            same_end = 0
            while (same_end < min(len(old_text), len(new_text)) - same_start
                   and old_text[len(old_text) - 1 - same_end] == new_text[len(new_text) - 1 - same_end]):
                same_end += 1
            first = start + same_start
            last = end - same_end
            styles: list[dict[str, Any]] = []
            for chunk, attributes in parts:
                styles.extend([attributes] * len(chunk))
            style = dict(styles[max(0, min(len(styles) - 1, first - start - (1 if first > start else 0)))])
            style[name] = link
            if last > first:
                del text[_u8(original[:first]):_u8(original[:last])]
            middle = new_text[same_start:len(new_text) - same_end]
            if middle:
                text.insert(_u8(original[:first]), middle, style)
            end = start + len(new_text)
            shown = original[:start] + new_text
        else:
            shown = original[:end]
        if new_href and new_href != value.get("href"):
            text.format(_u8(shown[:start]), _u8(shown[:end]), {name: link})
        changed += 1
    return changed


def _rewrite_children(parent: Any, decide: Decide) -> int:
    from pycrdt import XmlElement, XmlText

    changed = 0
    for child in list(parent.children):
        if not isinstance(child, XmlElement) or child.tag == s.CODE_BLOCK:
            continue
        if child.tag in s.TEXTBLOCKS:
            for run in list(child.children):
                if isinstance(run, XmlText):
                    changed += _rewrite_text(run, decide)
        else:
            changed += _rewrite_children(child, decide)
    return changed


def rewrite(doc: Any, decide: Decide) -> int:
    """Changes the note links of a note's document (pycrdt) as ``decide`` says, in one transaction; returns how many
    links changed."""
    from .doc import body_of

    with doc.transaction():
        return _rewrite_children(body_of(doc), decide)
