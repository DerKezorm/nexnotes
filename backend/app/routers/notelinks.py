"""Links between notes over HTTP (NOTES-33): the search for a note to link to, what became of the notes links lead to,
the headings of a note, the links to a note, and links that follow moved headings (``services/notelinks.py``)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..errors import error
from ..notedoc.anchors import MAX_ANCHOR
from ..services import notelinks

router = APIRouter(tags=["note links"])


class AnchorMoveIn(BaseModel):
    """A heading whose anchor changed: links to ``from`` lead to ``to`` from now on."""

    model_config = {"populate_by_name": True}

    from_: str = Field(alias="from", min_length=1, max_length=MAX_ANCHOR)
    to: str = Field(min_length=1, max_length=MAX_ANCHOR)
    old_text: str = Field(default="", max_length=1000)
    new_text: str = Field(default="", max_length=1000)


class AnchorMovesIn(BaseModel):
    moves: list[AnchorMoveIn] = Field(max_length=200)


@router.get("/api/note-links/find", summary="Notes to link to: titles holding the words, newest change first")
def find(db: DbSession, account: Account, q: str = Query(default="", max_length=200),
         limit: int = Query(default=20, ge=1, le=1000)) -> dict[str, Any]:
    return {"notes": notelinks.find(db, account, q, limit)}


@router.get("/api/note-links/targets", summary="What became of the notes links lead to")
def targets(db: DbSession, account: Account, ids: str = Query(default="", max_length=40 * notelinks.MAX_TARGETS)
            ) -> dict[str, Any]:
    wanted = [part.strip() for part in ids.split(",") if part.strip()]
    if len(wanted) > notelinks.MAX_TARGETS:
        raise error("invalid_input", "The input is not valid.", 422, fields=["ids"])
    return {"targets": notelinks.targets(db, account, wanted)}


@router.get("/api/notes/{note_id}/headings", summary="The headings of a note a link may lead to")
async def headings(note_id: str, account: Account) -> dict[str, Any]:
    return {"headings": await notelinks.headings(account, note_id)}


@router.get("/api/notes/{note_id}/backlinks", summary="The notes that link to a note")
def backlinks(note_id: str, db: DbSession, account: Account) -> dict[str, Any]:
    return notelinks.backlinks(db, account, note_id)


@router.post("/api/notes/{note_id}/anchors-moved", summary="Links from other notes follow renamed headings")
async def anchors_moved(note_id: str, body: AnchorMovesIn, account: Account) -> dict[str, int]:
    moves = [{"from": move.from_, "to": move.to, "old_text": move.old_text, "new_text": move.new_text}
             for move in body.moves]
    return {"changed": await notelinks.anchors_moved(account, note_id, moves)}
