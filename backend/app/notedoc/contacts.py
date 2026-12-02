"""Contacts from nexfolk in a note (NOTES-30), inside format "nexnotes-doc 1" without a node of their own.

A contact is a link whose target is its **contact address**: the contact's page in the nexfolk of the one who put it
in, with the reference nexnotes keeps for it in the fragment::

    https://folk.example.com/?k=<contact id>#nexnotes-contact=<reference>

* "als Name": the name as text with a ``link`` mark to the contact address;
* "als Karte": a ``linkPreview`` to the contact address, ``title`` the name, ``site`` "nexfolk", ``image`` the
  attachment of the photo (a ``linkimage`` of the note), ``description`` empty.

Both are known to every reader of format 1, so the published iPhone app and a tab opened before keep them, edit
around them and show them as a link or a link card; a click there opens the contact in nexfolk. Only nexnotes from
NOTES-30 on knows the fragment and shows the current data from nexfolk (``services/contacts.py``). The reference alone
opens nothing: the server keeps who put it in and in which notes it may be read.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from . import schema as s
from .doc import Doc, safe_href, to_json

#: The name of the fragment that marks a link as a contact.
FRAGMENT = "nexnotes-contact"
#: A reference: as long and of the same letters as the id of an attachment (the server makes 22 of base64url).
REFERENCE = re.compile(r"^[A-Za-z0-9_-]{16,32}$")
_IN_HREF = re.compile(r"#" + FRAGMENT + r"=([A-Za-z0-9_-]{16,32})$")
#: What a contact card names as its site.
SITE = "nexfolk"


def reference_of(href: Any) -> str | None:
    """The reference of a contact address, or ``None`` for any other link (only http and https)."""
    safe = safe_href(href)
    if safe is None or urlsplit(safe).scheme.lower() not in ("http", "https"):
        return None
    found = _IN_HREF.search(safe)
    return found.group(1) if found else None


def contact_href(base: str, contact_id: str, reference: str) -> str:
    """The contact address: the contact's page in nexfolk at ``base``, the reference in the fragment."""
    from urllib.parse import quote

    return f"{base.rstrip('/')}/?k={quote(contact_id, safe='')}#{FRAGMENT}={reference}"


def is_contact_card(node: dict[str, Any]) -> bool:
    return node.get("type") == s.LINK_PREVIEW and reference_of((node.get("attrs") or {}).get("href")) is not None


def contact_refs(source: Doc | dict[str, Any]) -> list[str]:
    """The references of the contacts a note holds, as names and as cards, in the order of the text, each once."""
    document = to_json(source) if isinstance(source, Doc) else source
    found: dict[str, None] = {}
    stack = list(reversed(document.get("content") or [])) if isinstance(document, dict) else []
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        if node.get("type") == s.LINK_PREVIEW:
            reference = reference_of((node.get("attrs") or {}).get("href"))
            if reference:
                found.setdefault(reference)
            continue
        if node.get("type") == s.TEXT:
            for mark in node.get("marks") or []:
                if isinstance(mark, dict) and mark.get("type") == s.LINK:
                    reference = reference_of((mark.get("attrs") or {}).get("href"))
                    if reference:
                        found.setdefault(reference)
            continue
        stack.extend(reversed(node.get("content") or []))
    return list(found)
