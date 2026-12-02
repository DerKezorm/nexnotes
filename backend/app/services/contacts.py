"""Contacts from nexfolk in notes (NOTES-30): search, put in, read back for everyone who sees the note.

nexnotes reads nexfolk over the connection of the module verbinden (purpose ``cards.read``, verbinden 0.3.0, V64): a
business card holds id, name, company, telephone numbers, mail addresses, a tag of the photo and the path that opens
the contact in nexfolk. In the note a contact is a link to its contact address (``notedoc/contacts.py``); the server
keeps the reference (``models_contacts``).

Who sees what (decisions of 02.12.2026):

* The data always come from nexfolk, over the connection of the one who put the contact in (its **owner**), for
  everyone who sees the note: members it is shared with, guests of a link, whether or not they have a nexfolk of
  their own (AC-6, AC-7). Only while the owner may still see the note (EC-3) and only in a note the reference is bound
  to: the one it was put into, or one its owner opened with it inside (EC-2). A reference copied elsewhere by somebody
  else stays a link with its text.
* The name and the photo as read last stay with the reference: what shows while nexfolk cannot be reached or the
  contact is gone there (AC-5). A card in the note carries the name and the photo (an attachment) itself as well.
* One question to nexfolk per owner and note opened (``?id=…`` for all of them, EC-8), answers kept for ``FRESH``
  seconds; the photo only when nexfolk names a new tag for it.
* A locked note (NOTES-16) never asks nexfolk: its text is the owner's alone.
"""

from __future__ import annotations

import base64
import binascii
import logging
import secrets
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import error
from ..models import Account, Note, utcnow
from ..models_contacts import NoteContact, NoteContactNote
from ..notedoc import contacts as doc_contacts
from ..notedoc.room import Access
from . import notes

logger = logging.getLogger("nexnotes.contacts")

PARTNER = "nexfolk"
PURPOSE = "cards.read"
#: How long an answer of nexfolk counts as current, in seconds (AC-4: "höchstens eine Minute alt").
FRESH = 60.0
#: References one question names at most (nexfolk's limit for ``?id=``).
MAX_REFS = 50
#: Searches one account may start per minute (typing in the dialog asks as it goes).
SEARCHES_PER_MINUTE = 60
#: Lengths kept of what nexfolk says.
MAX_NAME = 200
MAX_VALUE = 200
MAX_ITEMS = 10
#: A photo larger than this (as nexfolk sends it, before drawing anew) is left out.
MAX_PHOTO = 2 * 1024 * 1024

class ContactsError(Exception):
    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status

    def http(self) -> Exception:
        return error(self.code, self.message, self.status)


def _refused(code: str) -> ContactsError:
    """What a refusal of the module means for a member."""
    if code == "not_connected":
        return ContactsError("nexfolk_not_connected", "nexfolk is not connected.", 409)
    if code == "unreachable":
        return ContactsError("nexfolk_unreachable", "nexfolk cannot be reached right now.", 502)
    return ContactsError("nexfolk_refused", "nexfolk does not take the connection any more.", 409)


# --- Asking nexfolk ---------------------------------------------------------------------------------------------------


def _call(owner_id: int, path: str, params: dict[str, Any] | None = None) -> Any:
    """``GET <nexfolk>/api/v1/<path>`` over the owner's connection, in a session of its own (the module keeps the
    connection's state). The JSON of a 200; ``None`` for a 404; ``ContactsError`` for everything else."""
    from ..db import SessionLocal
    from ..vendor import nexverbinden
    from .verbinden_store import CONFIG, VerbindenStore

    with SessionLocal() as db:
        try:
            answer = nexverbinden.call(VerbindenStore(db), CONFIG, owner_id, PARTNER, "GET", "/api/v1/" + path,
                                       datetime.now(UTC), params=params)
        except nexverbinden.Refused as refusal:
            raise _refused(refusal.code) from None
    if answer.status == 404:
        return None
    if answer.status == 403:
        # A connection made without cards.read (another version of nexfolk, or areas taken away).
        raise ContactsError("nexfolk_purpose_missing", "nexfolk does not let nexnotes read contacts.", 409)
    if answer.status != 200 or not isinstance(answer.data, dict):
        raise ContactsError("nexfolk_unreachable", "nexfolk cannot be reached right now.", 502)
    return answer.data


def connection(db: Session, account_id: int) -> Any:
    """The account's connection with nexfolk through the module, or ``None``."""
    from .verbinden_store import VerbindenStore

    return VerbindenStore(db).connection(account_id, PARTNER)


def connected(db: Session, account_id: int) -> bool:
    return connection(db, account_id) is not None


def _text(value: Any, limit: int = MAX_VALUE) -> str:
    return " ".join(str(value).split())[:limit] if isinstance(value, str) else ""


def _items(value: Any) -> list[dict[str, str]]:
    found = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict) and _text(item.get("value")):
            found.append({"kind": _text(item.get("kind"), 40), "value": _text(item.get("value"))})
    return found[:MAX_ITEMS]


def _card(raw: Any) -> dict[str, Any] | None:
    """A business card as nexfolk sent it, cut to what nexnotes shows; ``None`` for anything that is no card."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"] or len(raw["id"]) > 64:
        return None
    tag = raw.get("photo")
    opens = raw.get("open")
    return {
        "id": raw["id"],
        "name": _text(raw.get("name"), MAX_NAME),
        "company": _text(raw.get("company")),
        "phones": _items(raw.get("phones")),
        "emails": _items(raw.get("emails")),
        "photo": _text(tag, 100) if isinstance(tag, str) and tag else None,
        # Only a path in nexfolk; the address of the connection goes in front of it.
        "open": opens if isinstance(opens, str) and opens.startswith("/") and not opens.startswith("//")
        and len(opens) <= 300 else None,
    }


# --- The account's brake ------------------------------------------------------------------------------------------

_searches: dict[int, list[float]] = {}
_brake_lock = threading.Lock()


def _search_allowed(account_id: int, now: float) -> bool:
    with _brake_lock:
        recent = [moment for moment in _searches.get(account_id, []) if now - moment < 60]
        if len(recent) >= SEARCHES_PER_MINUTE:
            _searches[account_id] = recent
            return False
        recent.append(now)
        _searches[account_id] = recent
        return True


def search(db: Session, account: Account, words: str) -> dict[str, Any]:
    """AC-1: the account's own contacts in nexfolk that hold the words (only the address books given to nexnotes)."""
    if not connected(db, account.id):
        raise _refused("not_connected")
    if not _search_allowed(account.id, time.monotonic()):
        raise ContactsError("slow_down", "Too many searches; wait a moment.", 429)
    words = " ".join(words.split())[:200]
    if not words:
        return {"cards": [], "more": False}
    answer = _call(account.id, "cards", {"q": words, "limit": "20"})
    cards = [card for card in (_card(raw) for raw in (answer or {}).get("cards") or []) if card]
    return {"cards": [_shown(card, None) for card in cards], "more": bool((answer or {}).get("more"))}


# --- Live answers, kept a minute ----------------------------------------------------------------------------------

_cache: dict[tuple[int, str], tuple[float, dict[str, Any] | None]] = {}
_cache_lock = threading.Lock()


def forget(owner_id: int | None = None) -> None:
    """Drops the answers kept (all, or one owner's): after a test, or when the connection changed."""
    with _cache_lock:
        for key in [key for key in _cache if owner_id is None or key[0] == owner_id]:
            _cache.pop(key, None)


def _cards_of(owner_id: int, contact_ids: list[str], now: float) -> dict[str, dict[str, Any] | None]:
    """The current cards of the owner's contacts: kept ones younger than ``FRESH``, the rest in one question per
    ``MAX_REFS``. ``None`` for a contact nexfolk does not give (gone, in the trash, a book not given)."""
    found: dict[str, dict[str, Any] | None] = {}
    asked: list[str] = []
    with _cache_lock:
        for contact_id in contact_ids:
            kept = _cache.get((owner_id, contact_id))
            if kept and now - kept[0] < FRESH:
                found[contact_id] = kept[1]
            else:
                asked.append(contact_id)
    for start in range(0, len(asked), MAX_REFS):
        part = asked[start:start + MAX_REFS]
        answer = _call(owner_id, "cards", {"id": part}) or {}
        given = {card["id"]: card for card in (_card(raw) for raw in answer.get("cards") or []) if card}
        with _cache_lock:
            for contact_id in part:
                found[contact_id] = given.get(contact_id)
                _cache[(owner_id, contact_id)] = (now, found[contact_id])
    return found


def _photo_from_nexfolk(owner_id: int, contact_id: str) -> bytes | None:
    """The contact's photo from nexfolk, drawn anew here (nothing of the file but its pixels), or ``None``."""
    from . import linkpreview

    answer = _call(owner_id, f"cards/{contact_id}/photo")
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(data, str) or len(data) > MAX_PHOTO * 4 // 3 + 4:
        return None
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None
    return linkpreview.redraw(raw)


# --- Putting a contact in -----------------------------------------------------------------------------------------


@dataclass
class Inserted:
    ref: str
    href: str
    name: str
    image: str | None


def insert(db: Session, account: Account, note_id: str, contact_id: str, *, card: bool) -> Inserted:
    """AC-2, AC-3: a contact of the account's nexfolk into a note it may write: the reference, its contact address,
    the name and, for a card, the photo as an attachment of the note (the card's ``image``). The browser puts the link
    or the card into the text."""
    note = notes.note_for(db, account, note_id, write=True)
    if note.locked:
        # EC-1: a locked note's text is its owner's alone; nexfolk is never asked about it.
        raise ContactsError("note_locked", "A locked note takes no contacts.", 409)
    found = connection(db, account.id)
    if found is None:
        raise _refused("not_connected")
    base = found.partner_base
    answer = _call(account.id, "cards", {"id": [contact_id]}) or {}
    cards = [one for one in (_card(raw) for raw in answer.get("cards") or []) if one and one["id"] == contact_id]
    if not cards:
        raise ContactsError("contact_not_found", "nexfolk has no such contact for nexnotes.", 404)
    current = cards[0]
    photo = _photo_from_nexfolk(account.id, contact_id) if current["photo"] else None
    reference = secrets.token_urlsafe(16)
    row = NoteContact(id=reference, owner_id=account.id, contact_id=contact_id, name=current["name"], photo=photo,
                      photo_tag=current["photo"] or "", checked_at=utcnow())
    db.add(row)
    db.flush()
    db.add(NoteContactNote(ref=reference, note_id=note.id))
    image = None
    if card and photo is not None:
        from . import attachments

        if attachments.has_room(db, note.owner_id, len(photo)):
            image = attachments.store_bytes(db, note.id, note.owner_id, attachments.LINK_PICTURE,
                                            current["name"] or doc_contacts.SITE, photo).id
    db.commit()
    with _cache_lock:
        _cache[(account.id, contact_id)] = (time.monotonic(), current)
    logger.info("A contact from nexfolk went into a note card=%s", card)
    return Inserted(ref=reference, href=doc_contacts.contact_href(base, contact_id, reference), name=current["name"],
                    image=image)


# --- Reading contacts back ----------------------------------------------------------------------------------------


def _shown(card: dict[str, Any], base: str | None) -> dict[str, Any]:
    return {
        "name": card["name"],
        "company": card["company"],
        "phones": card["phones"],
        "emails": card["emails"],
        "photo": bool(card["photo"]),
        "open": (base.rstrip("/") + card["open"]) if base and card.get("open") else None,
        **({"id": card["id"]} if base is None else {}),
    }


def _bound(db: Session, refs: Iterable[str], note_id: str) -> set[str]:
    wanted = list(refs)
    if not wanted:
        return set()
    return set(db.scalars(select(NoteContactNote.ref).where(NoteContactNote.note_id == note_id,
                                                            NoteContactNote.ref.in_(wanted))))


def readable(db: Session, note: Note, viewer: Account | None, refs: Iterable[str]) -> dict[str, NoteContact]:
    """EC-2: the references among ``refs`` that may be read in ``note``: bound to it, or the viewer's own (then bound
    to it from now on, as the viewer sees the note). Unknown references and those of others not bound fall away."""
    wanted = [ref for ref in dict.fromkeys(refs) if doc_contacts.REFERENCE.match(ref)][:MAX_REFS * 4]
    rows = {row.id: row for row in db.scalars(select(NoteContact).where(NoteContact.id.in_(wanted)))} if wanted else {}
    bound = _bound(db, rows, note.id)
    added = False
    for ref, row in rows.items():
        if ref not in bound and viewer is not None and row.owner_id == viewer.id:
            db.add(NoteContactNote(ref=ref, note_id=note.id))
            bound.add(ref)
            added = True
    if added:
        db.commit()
    return {ref: rows[ref] for ref in wanted if ref in bound}


def _owner_sees(db: Session, owner_id: int, note: Note) -> bool:
    """EC-3: the owner's connection reads only while the owner may see the note."""
    owner = db.get(Account, owner_id)
    return owner is not None and notes.access_to(db, owner, note) in (Access.WRITE, Access.READ)


def resolve(db: Session, note: Note, viewer: Account | None, refs: Iterable[str], *,
            with_open: bool = True) -> dict[str, dict[str, Any]]:
    """AC-4 to AC-7: the contacts of ``note`` among ``refs`` as everyone who sees it gets them: ``state`` ``live`` with
    the current card from nexfolk, or ``fallback`` (``reason`` ``unreachable`` or ``gone``) with the name and photo
    read last. ``open`` leads into nexfolk (left out for guests, ``with_open`` False)."""
    if note.locked:
        return {}
    rows = readable(db, note, viewer, refs)
    by_owner: dict[int, list[NoteContact]] = {}
    for row in rows.values():
        by_owner.setdefault(row.owner_id, []).append(row)
    out: dict[str, dict[str, Any]] = {}
    now = time.monotonic()
    changed = False
    for owner_id, owned in by_owner.items():
        cards: dict[str, dict[str, Any] | None] | None = None
        reason = "unreachable"
        found = connection(db, owner_id) if _owner_sees(db, owner_id, note) else None
        if found is not None:
            try:
                cards = _cards_of(owner_id, [row.contact_id for row in owned], now)
            except ContactsError as exc:
                logger.info("Contacts read from what was kept code=%s", exc.code)
        for row in owned:
            card = cards.get(row.contact_id) if cards is not None else None
            if card is None:
                out[row.id] = {"ref": row.id, "state": "fallback",
                               "reason": "gone" if cards is not None else reason, "name": row.name,
                               "company": "", "phones": [], "emails": [], "photo": row.photo is not None,
                               "open": None}
                continue
            changed |= _keep(row, card, owner_id)
            shown = _shown(card, found.partner_base if with_open and found is not None else None)
            shown.pop("id", None)
            shown["photo"] = row.photo is not None
            out[row.id] = {"ref": row.id, "state": "live", "reason": None, **shown}
    if changed:
        db.commit()
    return out


def _keep(row: NoteContact, card: dict[str, Any], owner_id: int) -> bool:
    """The name and, when nexfolk names a new tag, the photo as read now: the fallback of tomorrow (AC-5)."""
    changed = False
    if card["name"] and card["name"] != row.name:
        row.name, changed = card["name"], True
    tag = card["photo"] or ""
    if tag != row.photo_tag:
        try:
            row.photo = _photo_from_nexfolk(owner_id, row.contact_id) if tag else None
            row.photo_tag = tag
        except ContactsError as exc:
            logger.info("The photo of a contact stays as it was code=%s", exc.code)
            return changed
        changed = True
    if changed:
        row.checked_at = utcnow()
    return changed


def photo(db: Session, note: Note, viewer: Account | None, ref: str) -> bytes | None:
    """The photo of a contact of ``note`` as read last (a WebP drawn here), for whoever may read the reference there."""
    if note.locked:
        return None
    row = readable(db, note, viewer, [ref]).get(ref)
    return row.photo if row is not None else None
