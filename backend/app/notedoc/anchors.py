"""Jump links inside a note (NOTES-32): a link whose target is ``#<anchor>`` leads to a heading of the same note.

The anchor of a heading is its text as GitHub makes it: lower case, only letters, marks, digits, connector
punctuation, ``-`` and spaces kept, every space a ``-``; the same anchor a second time gets ``-1``, a third ``-2``
(github-slugger). A heading without a letter or digit has none. The browser (``interop/schema.mjs``
``headingAnchor``) and the iPhone app reckon the same; ``interop/cases.mjs`` holds the cases all of them check.

Nothing of this is in the document: format "nexnotes-doc 1" stays as it was, a jump link is the mark ``link`` with
such an ``href`` (NOTES-12 Technik).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from typing import Any

from . import schema as s

#: The longest anchor a jump link may name.
MAX_ANCHOR = 200
_JUMP = re.compile(r"^#([^\s#]{1," + str(MAX_ANCHOR) + r"})$")


def _kept(ch: str) -> bool:
    if ch in "- ":
        return True
    category = unicodedata.category(ch)
    return category[0] in "LMN" or category == "Pc"


def heading_anchor(text: str) -> str:
    """The anchor a heading of this text gets before counting (``""`` when nothing of it is kept)."""
    lowered = text.strip().lower()
    return "".join(ch for ch in lowered if _kept(ch)).replace(" ", "-")


def jump_anchor(href: Any) -> str | None:
    """The anchor a jump link names (``#einführung`` → ``einführung``), or ``None`` for any other target."""
    if not isinstance(href, str):
        return None
    found = _JUMP.match(href.strip())
    if not found:
        return None
    anchor = found.group(1)
    if any(unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp", "Zs") for ch in anchor):
        return None
    return anchor


def _text_of(node: dict[str, Any]) -> str:
    return "".join(
        child.get("text") or "" if child.get("type") == "text" else _text_of(child)
        for child in node.get("content") or []
        if isinstance(child, dict)
    )


def _headings(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for child in node.get("content") or []:
        if not isinstance(child, dict):
            continue
        if child.get("type") == s.HEADING:
            yield child
        else:
            yield from _headings(child)


def heading_anchors(document: dict[str, Any]) -> list[tuple[dict[str, Any], str]]:
    """Every heading of the document (ProseMirror JSON) that has an anchor, with it, in text order."""
    out: list[tuple[dict[str, Any], str]] = []
    seen: dict[str, int] = {}
    for heading in _headings(document):
        base = heading_anchor(_text_of(heading))
        if not base:
            continue
        anchor = base
        while anchor in seen:
            seen[base] += 1
            anchor = f"{base}-{seen[base]}"
        seen[anchor] = 0
        out.append((heading, anchor))
    return out


def jump_href(href: Any) -> str | None:
    """``href`` as a link may keep it when it is a jump link (``#<anchor>``), else ``None``."""
    anchor = jump_anchor(href)
    return None if anchor is None else "#" + anchor
