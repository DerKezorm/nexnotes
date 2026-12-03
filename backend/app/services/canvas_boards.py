"""Boards from nexcanvas in notes ("Einfügen › Board", module verbinden 0.4.0, V66, purpose ``boards.read``): nexnotes
is the guest, nexcanvas the host. Plan "Entwurf nexcanvas und nexnotes verbinden" (03.12.2026), rules N1 to N5 and the
answers proposed to F1 to F5:

* **N4, a link with a picture, never a copy:** a board goes into a note as a link card to the board in nexcanvas
  (``notedoc/boards.py``): its name, its space, its picture. Nothing of what lies on the board becomes a note.
* **N2 and F3, a snapshot:** the picture is taken when the board is put in and when somebody clicks "Auffrischen",
  never by itself, never live. When the board is gone or nexcanvas cannot be reached, the card keeps what it showed
  and the page says why.
* **F1:** "Auffrischen" asks over the connection of the one who clicks, who must be able to write the note; a board of
  another nexcanvas than the one connected is refused (``board_elsewhere``).
* **N5, one level deep:** nexcanvas draws the cards on the board as their words; here the picture is only pixels.

nexcanvas gives the picture as an SVG in JSON (the module reads JSON only), in the look of the page at that moment
(``dark`` or ``light``, decided 03.12.2026 after the first live test). The browser draws it and sends the pixels
back; the server draws them anew (``linkpreview.redraw``: a WebP from the pixels alone) and keeps them as an
attachment of the note (a ``linkimage``), so every reader of the note sees it, also the published iPhone app, the
guests of a link and the PDF. The SVG itself is never kept or served here.
"""

from __future__ import annotations

import base64
import binascii
import logging
import re
import threading
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from ..errors import error
from ..models import Account
from ..notedoc import boards as doc_boards
from . import notes

logger = logging.getLogger("nexnotes.boards")

PARTNER = "nexcanvas"
PURPOSE = "boards.read"
#: Where nexcanvas answers for ``boards.read`` (its ``routers/v1.py``).
BOARDS_PATH = "/api/v1/board-cards"
#: Searches one account may start per minute (typing in the dialog asks as it goes).
SEARCHES_PER_MINUTE = 60
#: The width nexcanvas draws the picture in (the card shows at most 800 pixels, ``linkpreview.PICTURE_EDGE``).
PICTURE_WIDTH = 800
#: The largest SVG taken from nexcanvas, and the largest picture the browser may send back (before drawing anew).
MAX_SVG = 2 * 1024 * 1024
MAX_PICTURE = 4 * 1024 * 1024
MAX_TITLE = 200
#: The looks nexcanvas draws a picture in; the page asks for its own.
LOOKS = ("dark", "light")
MAX_NAME = 80
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{3,8}$")


class BoardsError(Exception):
    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status

    def http(self) -> Exception:
        return error(self.code, self.message, self.status)


def _refused(code: str) -> BoardsError:
    """What a refusal of the module means for a member."""
    if code == "not_connected":
        return BoardsError("nexcanvas_not_connected", "nexcanvas is not connected.", 409)
    if code == "unreachable":
        return BoardsError("nexcanvas_unreachable", "nexcanvas cannot be reached right now.", 502)
    return BoardsError("nexcanvas_refused", "nexcanvas does not take the connection any more.", 409)


def _call(account_id: int, path: str, params: dict[str, Any] | None = None) -> Any:
    """``GET <nexcanvas><path>`` over the account's connection, in a session of its own (the module keeps the
    connection's state). Only ``GET``: nothing here can change a board (N1). The JSON of a 200; ``None`` for a 404;
    ``BoardsError`` for everything else."""
    from ..db import SessionLocal
    from ..vendor import nexverbinden
    from .verbinden_store import CONFIG, VerbindenStore

    with SessionLocal() as db:
        try:
            answer = nexverbinden.call(VerbindenStore(db), CONFIG, account_id, PARTNER, "GET", path,
                                       datetime.now(UTC), params=params)
        except nexverbinden.Refused as refusal:
            raise _refused(refusal.code) from None
    if answer.status == 404:
        return None
    if answer.status == 403:
        # A connection made without boards.read (another version of nexcanvas, or its spaces taken away).
        raise BoardsError("nexcanvas_purpose_missing", "nexcanvas does not let nexnotes read boards.", 409)
    if answer.status != 200 or not isinstance(answer.data, dict):
        raise BoardsError("nexcanvas_unreachable", "nexcanvas cannot be reached right now.", 502)
    return answer.data


def connection(db: Session, account_id: int) -> Any:
    """The account's connection with nexcanvas through the module, or ``None``."""
    from .verbinden_store import VerbindenStore

    return VerbindenStore(db).connection(account_id, PARTNER)


def _base(db: Session, account: Account) -> str:
    found = connection(db, account.id)
    if found is None:
        raise _refused("not_connected")
    return str(found.partner_base).rstrip("/")


def _text(value: Any, limit: int) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _space(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    color = _text(value.get("color"), 16)
    return {"name": _text(value.get("name"), MAX_NAME), "symbol": _text(value.get("symbol"), 40),
            "color": color if _COLOR.match(color) else ""}


def _open(base: str, path: Any) -> str | None:
    """The board in nexcanvas: only a path there, put behind the connection's address."""
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or len(path) > 300:
        return None
    return base + path


def board_of(raw: Any, base: str) -> dict[str, Any] | None:
    """A board as nexcanvas sent it, cut to what nexnotes shows (V66); ``None`` for anything that is no board."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not _ID.match(raw["id"]):
        return None
    return {
        "id": raw["id"],
        "title": _text(raw.get("title"), MAX_TITLE),
        "space": _space(raw.get("space")),
        "updated": raw["updated"] if isinstance(raw.get("updated"), str) and len(raw["updated"]) <= 40 else None,
        "open": _open(base, raw.get("open")),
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


def forget() -> None:
    with _brake_lock:
        _searches.clear()


# --- Finding, the picture -------------------------------------------------------------------------------------------


def search(db: Session, account: Account, words: str) -> dict[str, Any]:
    """The boards the connection may read that hold the words, the ones changed last first without words (only the
    spaces given to nexnotes)."""
    base = _base(db, account)
    if not _search_allowed(account.id, time.monotonic()):
        raise BoardsError("slow_down", "Too many searches; wait a moment.", 429)
    words = " ".join(words.split())[:200]
    answer = _call(account.id, BOARDS_PATH, {"q": words, "limit": "20"}) or {}
    found = [board for board in (board_of(raw, base) for raw in answer.get("boards") or []) if board]
    return {"boards": found, "more": bool(answer.get("more"))}


def _board(db: Session, account: Account, board_id: str) -> tuple[str, dict[str, Any] | None]:
    """The connection's address and the board as nexcanvas gives it now (``None``: gone, or not given)."""
    base = _base(db, account)
    if not _ID.match(board_id or ""):
        return base, None
    answer = _call(account.id, BOARDS_PATH, {"id": [board_id]}) or {}
    found = [board for board in (board_of(raw, base) for raw in answer.get("boards") or []) if board]
    return base, next((board for board in found if board["id"] == board_id), None)


def look_of(asked: Any) -> str:
    """The look the picture is drawn in: the page's (``dark`` or ``light``) at the moment of putting in or
    "Auffrischen"; anything else is ``light``."""
    return asked if asked in LOOKS else "light"


def picture(db: Session, account: Account, board_id: str, look: Any = "light") -> dict[str, Any]:
    """The board's picture as nexcanvas draws it (an SVG in ``look``), for the browser to draw into pixels. Never
    kept."""
    _base(db, account)
    if not _ID.match(board_id or ""):
        raise BoardsError("board_gone", "nexcanvas has no such board for nexnotes.", 404)
    answer = _call(account.id, f"{BOARDS_PATH}/{board_id}/picture",
                   {"look": look_of(look), "width": str(PICTURE_WIDTH)})
    if answer is None:
        raise BoardsError("board_gone", "nexcanvas has no such board for nexnotes.", 404)
    svg = answer.get("svg")
    if (answer.get("type") != "image/svg+xml" or not isinstance(svg, str) or len(svg) > MAX_SVG
            or not svg.lstrip().startswith("<svg")):
        raise BoardsError("board_picture_unreadable", "nexcanvas sent no picture nexnotes can read.", 502)
    return {"svg": svg}


def _pixels(sent: str | None) -> bytes | None:
    """The picture the browser drew, drawn anew here (nothing but its pixels), or ``None``."""
    from . import linkpreview

    if not sent:
        return None
    if len(sent) > MAX_PICTURE * 4 // 3 + 4:
        raise BoardsError("too_large", "The picture is too large.", 413)
    try:
        raw = base64.b64decode(sent, validate=True)
    except (binascii.Error, ValueError):
        raise BoardsError("invalid_input", "The input is not valid.", 422) from None
    return linkpreview.redraw(raw)


# --- Putting in, taking a new picture -------------------------------------------------------------------------------


def put(db: Session, account: Account, note_id: str, board_id: str, sent: str | None,
        href: str | None = None) -> dict[str, Any]:
    """A board into a note the account may write, or a new picture of one in it (``href``: the card's board address,
    "Auffrischen"): the attributes of the link card (``linkPreview``) the browser puts into the text. The picture is
    an attachment of the note; without one the card shows name and space only."""
    note = notes.note_for(db, account, note_id, write=True)
    if note.locked:
        # A locked note's text is its owner's alone; nexcanvas is never asked about it.
        raise BoardsError("note_locked", "A locked note takes no boards.", 409)
    if href is not None:
        known = doc_boards.board_of(href)
        if known is None or known[1] != board_id:
            raise BoardsError("invalid_input", "The input is not valid.", 422)
        if known[0].rstrip("/").lower() != _base(db, account).lower():
            # F1: a board of another nexcanvas than the one connected is not read over this connection.
            raise BoardsError("board_elsewhere", "The board is in another nexcanvas than the one connected.", 409)
    base, board = _board(db, account, board_id)
    if board is None:
        raise BoardsError("board_gone", "nexcanvas has no such board for nexnotes.", 404)
    pixels = _pixels(sent)
    image = None
    if pixels is not None:
        from . import attachments

        if attachments.has_room(db, note.owner_id, len(pixels)):
            image = attachments.store_bytes(db, note.id, note.owner_id, attachments.LINK_PICTURE,
                                            board["title"] or doc_boards.SITE, pixels).id
    db.commit()
    at = int(datetime.now(UTC).timestamp() * 1000)
    logger.info("A board from nexcanvas went into a note again=%s picture=%s", href is not None, image is not None)
    space = board["space"] or {}
    return {"href": doc_boards.board_href(base, board_id, at), "title": board["title"] or None,
            "site": doc_boards.SITE, "description": space.get("name") or None, "image": image}
