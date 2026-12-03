"""Notes for a board in nexcanvas under ``/api/v1/note-cards`` (verbinden 0.4.0, V66, ``services/note_cards.py``).

Only the token of a connection (``nnx_``) whose purposes hold ``notes.read`` opens these routes, and only in the
folders the account gave it; an API key opens none of them, and the connection's token none of the other routes of
``/api/v1`` (``api_v1.wall``). Every route asks ``nexverbinden.require(caller, "notes.read")``; nothing here writes
(rule N1 of the plan: the card on the board is never written back).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from ..db import SessionLocal
from ..services import apibrake, logs, note_cards
from ..services.apiaccess import Caller, Refused
from .api_v1 import ERRORS, _bearer, _connection

router = APIRouter(prefix="/api/v1", tags=["api"], responses=ERRORS)


def _note_reader(request: Request) -> Caller:
    """The account behind a connection's token with ``notes.read``, limited to the folders given."""
    from ..vendor import nexverbinden

    if request.headers.get("origin"):
        raise Refused("origin_refused")
    token = _bearer(request)
    if not token:
        refusal = nexverbinden.Refused("token_invalid")
        raise HTTPException(status_code=refusal.status, detail=refusal.as_dict())
    # Only a connection's token is known to the module: an API key answers token_invalid like one that is not there.
    caller = _connection(token, note_cards.PURPOSE)
    if not apibrake.allow(caller.token_id):
        raise Refused("slow_down", headers={"Retry-After": "60"})
    logs.set_actor(caller.account.name)
    return caller


NoteReader = Annotated[Caller, Depends(_note_reader)]


@router.get("/note-cards", summary="Notes for a board in nexcanvas: by words, by id, or the ones changed last")
def cards_for_a_board(
    caller: NoteReader,
    q: Annotated[str, Query(max_length=200)] = "",
    note_id: Annotated[list[str] | None, Query(alias="id")] = None,
    limit: Annotated[int, Query(ge=1, le=note_cards.MAX_NOTES)] = 20,
) -> dict[str, Any]:
    """With ``id`` (repeated, at most 50) these notes in that order, leaving out any the connection does not reach;
    with ``q`` the notes whose title or text hold the words; else the ones changed last. A note names only id, title,
    text, checklist, folder, when it changed and the path that opens it."""
    with SessionLocal() as db:
        if note_id is not None:
            if len(note_id) > note_cards.MAX_NOTES:
                raise Refused("invalid_input", f"At most {note_cards.MAX_NOTES} notes at once.")
            return note_cards.by_ids(db, caller, note_id)
        return note_cards.search_cards(db, caller, q, limit)


@router.get("/note-cards/{note_id}", summary="One note for a board in nexcanvas")
def note_card(note_id: Annotated[str, Path(min_length=1, max_length=36)], caller: NoteReader) -> dict[str, Any]:
    with SessionLocal() as db:
        found = note_cards.one(db, caller, note_id)
    if found is None:
        raise Refused("not_found")
    return found
