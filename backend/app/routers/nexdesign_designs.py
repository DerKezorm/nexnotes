"""Designs from nexdesign in notes over HTTP ("Einfügen › Design", verbinden 0.5.0, ``services/nexdesign_designs.py``):
whether nexdesign is connected, the search of the dialog, a small picture of a design for the dialog, putting a design
into a note and taking a new picture of one ("Auffrischen")."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from fastapi import Path as PathParam
from pydantic import BaseModel, Field

from ..deps import Account, DbSession
from ..services import nexdesign_designs
from ..services.nexdesign_designs import DesignsError

router = APIRouter(tags=["designs"])

NoteId = Annotated[str, PathParam(min_length=1, max_length=36)]
DesignId = Annotated[str, PathParam(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]


@router.get("/api/nexdesign/status", summary="Whether nexdesign is connected, for the dialog \"Design einfügen\"")
def status(account: Account, db: DbSession) -> dict[str, Any]:
    return {"connected": nexdesign_designs.connection(db, account.id) is not None}


@router.get("/api/nexdesign/designs", summary="The designs in nexdesign the connection may read, by words")
def search(account: Account, db: DbSession, q: Annotated[str, Query(max_length=200)] = "") -> dict[str, Any]:
    try:
        return nexdesign_designs.search(db, account, q)
    except DesignsError as exc:
        raise exc.http() from None


@router.get("/api/nexdesign/designs/{design_id}/thumb", summary="A small picture of a design's first page")
def thumb(design_id: DesignId, account: Account, db: DbSession) -> Response:
    try:
        pixels = nexdesign_designs.thumb(db, account, design_id)
    except DesignsError as exc:
        raise exc.http() from None
    return Response(pixels, media_type="image/webp", headers={"Cache-Control": "private, max-age=300"})


class DesignIn(BaseModel):
    #: The design's id in nexdesign, as the search gave it.
    design: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    #: "Auffrischen": the design address of the card that takes the new picture.
    href: str | None = Field(default=None, max_length=2000)


@router.post("/api/notes/{note_id}/designs", summary="Put a design from nexdesign into a note, or take a new picture")
def put(note_id: NoteId, body: DesignIn, account: Account, db: DbSession) -> dict[str, Any]:
    """The attributes of the link card; the browser puts it into the text (or sets them on the card it refreshes)."""
    try:
        return nexdesign_designs.put(db, account, note_id, body.design, body.href)
    except DesignsError as exc:
        raise exc.http() from None
