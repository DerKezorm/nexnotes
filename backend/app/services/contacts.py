"""Contacts from nexfolk in notes (NOTES-30): search, put in, read back for everyone who sees the note.

nexnotes reads nexfolk over the connection of the module verbinden (purpose ``cards.read``, verbinden 0.3.0, V64): a
business card holds id, name, company, telephone numbers, mail addresses, a tag of the photo and the path that opens
the contact in nexfolk. In the note a contact is a link to its contact address (``notedoc/contacts.py``); the server
keeps the reference (``models_contacts``).

Who sees what (decisions of 02.12.2026):

* The data always come from nexfolk, over the connection of the one who put the contact in (its **owner**), for
  everyone who sees the note: members it is shared with, guests of a link, whether or not they have a nexfolk of
  their own (AC-6, AC-7). Only in a note the reference is bound to (EC-2): the one it was put into, one its owner
  opened with it inside, and one somebody carried it into who could see it (below). A reference copied elsewhere by
  somebody else stays a link with its text.
* Where it shows (``_showing``): a note bound by the owner while the owner may see it (EC-3); a note it was carried
  into while the one who carried it may see that note and a note where it shows. Carried means: a copy of a note (the
  web's "Duplizieren", MCP ``duplicate_note``, a folder duplicated with its notes; ``carry``) or a paste by hand
  (``bind``, asked by the browser after a paste) by somebody who may see a note where it shows. So nobody reads a
  contact they could not see: a paste by somebody who never saw it, or no longer sees it, binds nothing; a copy falls
  back to name and photo once its maker no longer sees the original (decision of 02.12.2026).
* The name and the photo as read last stay with the reference: what shows while nexfolk cannot be reached or the
  contact is gone there (AC-5). A card in the note carries the name and the photo (an attachment) itself as well.
* One question to nexfolk per owner and note opened (``?id=…`` for all of them, EC-8), answers kept for ``FRESH``
  seconds; the photo only when nexfolk names a new tag for it.
* The page of a link for guests waits at most ``GUEST_SECONDS`` for nexfolk, all questions together, then shows name
  and photo from the note (decision of 02.12.2026; members wait as long as the module verbinden lets a request take).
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
#: How long the page of a link for guests waits for nexfolk, all questions together, in seconds.
GUEST_SECONDS = 3.0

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


class _Deadline:
    """How long questions to nexfolk may still take together; without a limit, as long as the module lets each."""

    def __init__(self, seconds: float | None) -> None:
        self.until = time.monotonic() + seconds if seconds is not None else None

    def left(self) -> float | None:
        """The seconds left (``None``: no limit); ``ContactsError`` ``nexfolk_unreachable`` once none are."""
        if self.until is None:
            return None
        left = self.until - time.monotonic()
        if left <= 0:
            raise ContactsError("nexfolk_unreachable", "nexfolk did not answer in time.", 502)
        return left


#: No limit beyond the module's own.
_NO_DEADLINE = _Deadline(None)


def _call(owner_id: int, path: str, params: dict[str, Any] | None = None, *, seconds: float | None = None) -> Any:
    """``GET <nexfolk>/api/v1/<path>`` over the owner's connection, in a session of its own (the module keeps the
    connection's state). The JSON of a 200; ``None`` for a 404; ``ContactsError`` for everything else. ``seconds``
    shortens how long the request may take (the module's ``AppConfig.seconds``, also for renewing the token)."""
    from dataclasses import replace

    from ..db import SessionLocal
    from ..vendor import nexverbinden
    from .verbinden_store import CONFIG, VerbindenStore

    config = CONFIG if seconds is None else replace(CONFIG, seconds=min(CONFIG.seconds, seconds))
    with SessionLocal() as db:
        try:
            answer = nexverbinden.call(VerbindenStore(db), config, owner_id, PARTNER, "GET", "/api/v1/" + path,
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


def _cards_of(owner_id: int, contact_ids: list[str], now: float,
              deadline: _Deadline = _NO_DEADLINE) -> dict[str, dict[str, Any] | None]:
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
        answer = _call(owner_id, "cards", {"id": part}, seconds=deadline.left()) or {}
        given = {card["id"]: card for card in (_card(raw) for raw in answer.get("cards") or []) if card}
        with _cache_lock:
            for contact_id in part:
                found[contact_id] = given.get(contact_id)
                _cache[(owner_id, contact_id)] = (now, found[contact_id])
    return found


def _photo_from_nexfolk(owner_id: int, contact_id: str, deadline: _Deadline = _NO_DEADLINE) -> bytes | None:
    """The contact's photo from nexfolk, drawn anew here (nothing of the file but its pixels), or ``None``."""
    from . import linkpreview

    answer = _call(owner_id, f"cards/{contact_id}/photo", seconds=deadline.left())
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


def _own(db: Session, ref: str, note_id: str) -> bool:
    """Binds ``ref`` to the note as its owner's own (put in or opened by the owner); answers whether it changed."""
    found = db.get(NoteContactNote, (ref, note_id))
    if found is None:
        db.add(NoteContactNote(ref=ref, note_id=note_id))
        return True
    if found.via_id is not None:
        found.via_id = None
        return True
    return False


def readable(db: Session, note: Note, viewer: Account | None, refs: Iterable[str]) -> dict[str, NoteContact]:
    """EC-2: the references among ``refs`` that may be read in ``note``: bound to it, or the viewer's own (then bound
    to it from now on, as the viewer sees the note). Unknown references and those of others not bound fall away."""
    wanted = [ref for ref in dict.fromkeys(refs) if doc_contacts.REFERENCE.match(ref)][:MAX_REFS * 4]
    rows = {row.id: row for row in db.scalars(select(NoteContact).where(NoteContact.id.in_(wanted)))} if wanted else {}
    bound = _bound(db, rows, note.id)
    added = False
    for ref, row in rows.items():
        if viewer is not None and row.owner_id == viewer.id:
            added |= _own(db, ref, note.id)
            bound.add(ref)
    if added:
        db.commit()
    return {ref: rows[ref] for ref in wanted if ref in bound}


class _Sight:
    """Who may see which note, asked once per question (``notes.access_to``)."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.seen: dict[tuple[int, str], bool] = {}

    def sees(self, account_id: int | None, note_id: str) -> bool:
        if account_id is None:
            return False
        key = (account_id, note_id)
        if key not in self.seen:
            account = self.db.get(Account, account_id)
            note = self.db.get(Note, note_id)
            self.seen[key] = account is not None and note is not None and notes.access_to(
                self.db, account, note) in (Access.WRITE, Access.READ)
        return self.seen[key]


def _showing(db: Session, row: NoteContact, sight: _Sight) -> set[str]:
    """The notes the reference shows its details in: bound by its owner while the owner may see them (EC-3); carried
    there by somebody while that one may see the note and a note it shows in (one step after the other, so a copy of
    a copy counts as long as every one who carried it on still may see where it came from)."""
    bindings = db.execute(select(NoteContactNote.note_id, NoteContactNote.via_id)
                          .where(NoteContactNote.ref == row.id)).all()
    showing = {note_id for note_id, via in bindings if via is None and sight.sees(row.owner_id, note_id)}
    carried = [(note_id, via) for note_id, via in bindings if via is not None]
    grew = True
    while grew:
        grew = False
        for note_id, via in carried:
            if note_id in showing or not sight.sees(via, note_id):
                continue
            if any(sight.sees(via, other) for other in showing):
                showing.add(note_id)
                grew = True
    return showing


def bind(db: Session, account: Account, note_id: str, refs: Iterable[str]) -> list[str]:
    """A paste by hand (decision of 02.12.2026): the references the account just put into a note it may write are
    bound to it when the account may see a note where they show; their owner's own are bound as when opened. The
    others stay as they were (a link with its text, EC-2). Answers the references bound now."""
    note = notes.note_for(db, account, note_id, write=True)
    if note.locked:
        return []
    wanted = [ref for ref in dict.fromkeys(refs) if doc_contacts.REFERENCE.match(ref)][:MAX_REFS]
    rows = list(db.scalars(select(NoteContact).where(NoteContact.id.in_(wanted)))) if wanted else []
    sight = _Sight(db)
    bound: list[str] = []
    for row in rows:
        if row.owner_id == account.id:
            _own(db, row.id, note.id)
        elif db.get(NoteContactNote, (row.id, note.id)) is None:
            if not any(sight.sees(account.id, other) for other in _showing(db, row, sight)):
                continue
            db.add(NoteContactNote(ref=row.id, note_id=note.id, via_id=account.id))
        bound.append(row.id)
    db.commit()
    if bound:
        logger.info("Contacts pasted into a note were bound count=%s", len(bound))
    return bound


def carry(db: Session, pairs: Iterable[tuple[str, str]], account_id: int) -> None:
    """A copy (decision of 02.12.2026): every reference bound to an original is bound to its copy too, carried by
    the account that copied (its owner's own when that is the owner). In the caller's transaction, before its commit."""
    copies = dict(pairs)
    if not copies:
        return
    found = db.execute(select(NoteContactNote.ref, NoteContactNote.note_id, NoteContact.owner_id)
                       .join(NoteContact, NoteContact.id == NoteContactNote.ref)
                       .where(NoteContactNote.note_id.in_(list(copies)))).all()
    for ref, original, owner_id in found:
        carrier = None if owner_id == account_id else account_id
        db.add(NoteContactNote(ref=ref, note_id=copies[original], via_id=carrier))


def resolve(db: Session, note: Note, viewer: Account | None, refs: Iterable[str], *,
            with_open: bool = True, seconds: float | None = None) -> dict[str, dict[str, Any]]:
    """AC-4 to AC-7: the contacts of ``note`` among ``refs`` as everyone who sees it gets them: ``state`` ``live`` with
    the current card from nexfolk, or ``fallback`` (``reason`` ``unreachable`` or ``gone``) with the name and photo
    read last. ``open`` leads into nexfolk (left out for guests, ``with_open`` False). ``seconds``: how long all
    questions to nexfolk may take together (the page for guests, ``GUEST_SECONDS``); what did not come in time falls
    back."""
    if note.locked:
        return {}
    deadline = _Deadline(seconds)
    rows = readable(db, note, viewer, refs)
    sight = _Sight(db)
    by_owner: dict[tuple[int, bool], list[NoteContact]] = {}
    for row in rows.values():
        # EC-3 and what was carried: the details only where the reference shows; elsewhere name and photo.
        by_owner.setdefault((row.owner_id, note.id in _showing(db, row, sight)), []).append(row)
    out: dict[str, dict[str, Any]] = {}
    now = time.monotonic()
    changed = False
    for (owner_id, shows), owned in by_owner.items():
        cards: dict[str, dict[str, Any] | None] | None = None
        reason = "unreachable"
        found = connection(db, owner_id) if shows else None
        if found is not None:
            try:
                cards = _cards_of(owner_id, [row.contact_id for row in owned], now, deadline)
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
            changed |= _keep(row, card, owner_id, deadline)
            shown = _shown(card, found.partner_base if with_open and found is not None else None)
            shown.pop("id", None)
            shown["photo"] = row.photo is not None
            out[row.id] = {"ref": row.id, "state": "live", "reason": None, **shown}
    if changed:
        db.commit()
    return out


def _keep(row: NoteContact, card: dict[str, Any], owner_id: int, deadline: _Deadline = _NO_DEADLINE) -> bool:
    """The name and, when nexfolk names a new tag, the photo as read now: the fallback of tomorrow (AC-5)."""
    changed = False
    if card["name"] and card["name"] != row.name:
        row.name, changed = card["name"], True
    tag = card["photo"] or ""
    if tag != row.photo_tag:
        try:
            row.photo = _photo_from_nexfolk(owner_id, row.contact_id, deadline) if tag else None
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
