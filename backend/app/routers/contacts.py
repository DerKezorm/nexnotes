"""Contacts from nexfolk in notes over HTTP (NOTES-30, ``services/contacts.py``): whether nexfolk is connected, the
search of the dialog "Kontakt einfügen", putting a contact into a note, binding contacts pasted into a note, and reading
the contacts of a note back with their photos. Guests of a link read them through ``routers/shares.py``."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from fastapi import Path as PathParam
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..errors import error
from ..services import contacts, notes
from ..services.contacts import ContactsError

router = APIRouter(tags=["contacts"])

NoteId = Annotated[str, PathParam(min_length=1, max_length=36)]
Ref = Annotated[str, PathParam(min_length=16, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")]


class ContactIn(BaseModel):
    #: The contact's id in nexfolk, as the search gave it.
    contact: str = Field(min_length=1, max_length=64)
    #: As a card (with its photo) instead of the name in the text.
    card: bool = False


@router.get("/api/contacts/status", summary="Whether nexfolk is connected, for the dialog \"Kontakt einfügen\"")
def status(account: Account, db: DbSession) -> dict[str, Any]:
    return {"connected": contacts.connected(db, account.id)}


@router.get("/api/contacts/search", summary="The account's contacts in nexfolk that hold the words")
def search(account: Account, db: DbSession, q: Annotated[str, Query(max_length=200)] = "") -> dict[str, Any]:
    try:
        return contacts.search(db, account, q)
    except ContactsError as exc:
        raise exc.http() from None


@router.post("/api/notes/{note_id}/contacts", status_code=201, summary="Put a contact from nexfolk into a note")
def insert(note_id: NoteId, body: ContactIn, account: Account, db: DbSession) -> dict[str, Any]:
    """The reference and its contact address; the browser puts the name (a link) or the card into the text."""
    try:
        done = contacts.insert(db, account, note_id, body.contact, card=body.card)
    except ContactsError as exc:
        raise exc.http() from None
    return {"ref": done.ref, "href": done.href, "name": done.name, "image": done.image}


class BindIn(BaseModel):
    #: The references of the contacts just pasted into the note.
    refs: list[Annotated[str, Field(min_length=16, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")]] = Field(
        max_length=contacts.MAX_REFS)


@router.post("/api/notes/{note_id}/contacts/bind", summary="Bind contacts pasted into a note")
def bind(note_id: NoteId, body: BindIn, account: Account, db: DbSession) -> dict[str, Any]:
    """After a paste: the contacts show their details in this note too when the account may see them in another one;
    the others stay a link with its text until whoever put them in opens the note."""
    return {"bound": contacts.bind(db, account, note_id, body.refs)}


@router.get("/api/notes/{note_id}/contacts", summary="The contacts of a note, current from nexfolk or as kept")
def resolve(note_id: NoteId, account: Account, db: DbSession,
            ref: Annotated[list[str] | None, Query()] = None) -> dict[str, Any]:
    note = notes.note_for(db, account, note_id)
    found = contacts.resolve(db, note, account, ref or [])
    return {"contacts": list(found.values())}


@router.get("/api/notes/{note_id}/contacts/{ref}/photo", summary="The photo of a contact of a note")
def photo(note_id: NoteId, ref: Ref, account: Account, db: DbSession) -> Response:
    note = notes.note_for(db, account, note_id)
    picture = contacts.photo(db, note, account, ref)
    if picture is None:
        raise error("not_found", "Not found.", 404)
    return Response(picture, media_type="image/webp",
                    headers={"Cache-Control": "private, no-cache", "X-Content-Type-Options": "nosniff"})
