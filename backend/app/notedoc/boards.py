"""Boards from nexcanvas in a note ("Einfügen › Board", verbinden 0.4.0, V66), inside format "nexnotes-doc 1" without a
node of their own.

A board is a ``linkPreview`` whose target is its **board address**: the board in the nexcanvas of the one who put it
in, with the moment its picture was taken in the fragment::

    https://canvas.example.com/b/<board id>#nexnotes-board=<milliseconds since 1970>

``title`` is the board's name, ``description`` the name of its space, ``site`` "nexcanvas", ``image`` the picture as
an attachment of the note (a ``linkimage``, pixels drawn here: a snapshot, never live, rule N2 of the plan "Entwurf
nexcanvas und nexnotes verbinden"). Every reader of format 1 keeps it, so the published iPhone app shows it as a link
card that opens the board. Only nexnotes from verbinden 0.4.0 on knows the fragment and offers "Auffrischen".

Rule N5 (one level deep): the picture comes from nexcanvas with the cards on the board drawn as their words, and a
note read for a board (``notes.read``) names a board in it only as the line "Board: <title>", never its picture.
"""

from __future__ import annotations

import re
from typing import Any

from . import schema as s
from .doc import safe_href

#: The name of the fragment that marks a link card as a board.
FRAGMENT = "nexnotes-board"
#: What a board card names as its site.
SITE = "nexcanvas"
#: The board's own address in nexcanvas (``/b/<id>``) and the moment of its picture.
_HREF = re.compile(r"^(https?://[^#\s]+?)/b/([A-Za-z0-9_-]{1,64})#" + FRAGMENT + r"=(\d{1,15})$", re.IGNORECASE)
#: How a note read for a board (``notes.read``) names a board in it: the same word in German and English.
LINE = "Board: {title}"


def board_of(href: Any) -> tuple[str, str, int] | None:
    """The address of nexcanvas, the board's id and the moment of its picture (milliseconds) of a board address;
    ``None`` for any other link."""
    safe = safe_href(href)
    found = _HREF.match(safe) if safe else None
    if found is None:
        return None
    return found.group(1), found.group(2), int(found.group(3))


def board_href(base: str, board_id: str, at_ms: int) -> str:
    """The board address: the board in nexcanvas at ``base``, the moment of its picture in the fragment."""
    return f"{base.rstrip('/')}/b/{board_id}#{FRAGMENT}={int(at_ms)}"


def is_board_card(node: dict[str, Any]) -> bool:
    return node.get("type") == s.LINK_PREVIEW and board_of((node.get("attrs") or {}).get("href")) is not None


def line_of(node: dict[str, Any]) -> str:
    """A board card as one line of text (N5): its name, never its picture."""
    attrs = node.get("attrs") or {}
    return LINE.format(title=" ".join(str(attrs.get("title") or "").split()) or SITE)
