"""Designs from nexdesign in a note ("Einfügen › Design", verbinden 0.5.0, V67, DESIGN-23), inside format
"nexnotes-doc 1" without a node of their own.

A design is a ``linkPreview`` whose target is its **design address**: the design in the nexdesign of the one who put it
in, with the moment its picture was taken in the fragment::

    https://design.example.com/design/<design id>#nexnotes-design=<milliseconds since 1970>

``title`` is the design's name, ``site`` "nexdesign", ``image`` the picture of its first page as an attachment of the
note (a ``linkimage``: a snapshot, never live). Every reader of format 1 keeps it, so the published iPhone app shows it
as a link card that opens the design. Only nexnotes from verbinden 0.5.0 on knows the fragment and offers
"Auffrischen".
"""

from __future__ import annotations

import re
from typing import Any

from . import schema as s
from .doc import safe_href

#: The name of the fragment that marks a link card as a design.
FRAGMENT = "nexnotes-design"
#: What a design card names as its site.
SITE = "nexdesign"
#: The design's own address in nexdesign (``/design/<id>``) and the moment of its picture.
_HREF = re.compile(r"^(https?://[^#\s]+?)/design/([A-Za-z0-9_-]{1,64})#" + FRAGMENT + r"=(\d{1,15})$", re.IGNORECASE)


def design_of(href: Any) -> tuple[str, str, int] | None:
    """The address of nexdesign, the design's id and the moment of its picture (milliseconds) of a design address;
    ``None`` for any other link."""
    safe = safe_href(href)
    found = _HREF.match(safe) if safe else None
    if found is None:
        return None
    return found.group(1), found.group(2), int(found.group(3))


def design_href(base: str, design_id: str, at_ms: int) -> str:
    """The design address: the design in nexdesign at ``base``, the moment of its picture in the fragment."""
    return f"{base.rstrip('/')}/design/{design_id}#{FRAGMENT}={int(at_ms)}"


def is_design_card(node: dict[str, Any]) -> bool:
    return node.get("type") == s.LINK_PREVIEW and design_of((node.get("attrs") or {}).get("href")) is not None
