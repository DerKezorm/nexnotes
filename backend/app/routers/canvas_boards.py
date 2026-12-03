"""Boards from nexcanvas in notes over HTTP ("Einfügen › Board", verbinden 0.4.0, ``services/canvas_boards.py``):
whether nexcanvas is connected, the search of the dialog, a board's picture for the browser to draw, putting a board
into a note and taking a new picture of one ("Auffrischen")."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query
from fastapi import Path as PathParam
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import canvas_boards
from ..services.canvas_boards import BoardsError

router = APIRouter(tags=["boards"])

NoteId = Annotated[str, PathParam(min_length=1, max_length=36)]
BoardId = Annotated[str, PathParam(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]


@router.get("/api/canvas/status", summary="Whether nexcanvas is connected, for the dialog \"Board einfügen\"")
def status(account: Account, db: DbSession) -> dict[str, Any]:
    return {"connected": canvas_boards.connection(db, account.id) is not None}


@router.get("/api/canvas/boards", summary="The boards in nexcanvas the connection may read, by words")
def search(account: Account, db: DbSession, q: Annotated[str, Query(max_length=200)] = "") -> dict[str, Any]:
    try:
        return canvas_boards.search(db, account, q)
    except BoardsError as exc:
        raise exc.http() from None


@router.get("/api/canvas/boards/{board_id}/picture", summary="A board's picture from nexcanvas to draw")
def picture(board_id: BoardId, account: Account, db: DbSession,
            look: Annotated[str, Query(max_length=10)] = "light") -> dict[str, Any]:
    """``look``: the page's look (``dark`` or ``light``); anything else is drawn light."""
    try:
        return canvas_boards.picture(db, account, board_id, look)
    except BoardsError as exc:
        raise exc.http() from None


class BoardIn(BaseModel):
    #: The board's id in nexcanvas, as the search gave it.
    board: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    #: The picture the browser drew from the SVG, as base64 (PNG, JPEG or WebP); empty: the card without a picture.
    picture: str | None = Field(default=None, max_length=canvas_boards.MAX_PICTURE * 4 // 3 + 4)
    #: "Auffrischen": the board address of the card that takes the new picture.
    href: str | None = Field(default=None, max_length=2000)


@router.post("/api/notes/{note_id}/boards", summary="Put a board from nexcanvas into a note, or take a new picture")
def put(note_id: NoteId, body: BoardIn, account: Account, db: DbSession) -> dict[str, Any]:
    """The attributes of the link card; the browser puts it into the text (or sets them on the card it refreshes)."""
    try:
        return canvas_boards.put(db, account, note_id, body.board, body.picture, body.href)
    except BoardsError as exc:
        raise exc.http() from None
