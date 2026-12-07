"""Designs from nexdesign in notes ("Einfügen › Design", module verbinden 0.5.0, V67, purpose ``designs.read``,
DESIGN-23): nexnotes is the guest, nexdesign the host:

* **A link with a picture, never a copy:** a design goes into a note as a link card to the design in nexdesign
  (``notedoc/designs.py``): its name and the picture of its first page.
* **A snapshot:** the picture is taken when the design is put in and when somebody clicks "Auffrischen", never by
  itself, never live. When the design is gone or nexdesign cannot be reached, the card keeps what it showed and the
  page says why.
* "Auffrischen" asks over the connection of the one who clicks, who must be able to write the note; a design of
  another nexdesign than the one connected is refused (``design_elsewhere``).

nexdesign sends the picture as a JPEG in JSON (the module reads JSON only), drawn on its server from the last saved
state. nexnotes draws it anew (``linkpreview.redraw``: a WebP from the pixels alone) and keeps it as an attachment of
the note (a ``linkimage``), so every reader of the note sees it, also the iPhone app, the guests of a link and the PDF.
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
from ..notedoc import designs as doc_designs
from . import notes

logger = logging.getLogger("nexnotes.designs")

PARTNER = "nexdesign"
PURPOSE = "designs.read"
#: Where nexdesign answers for ``designs.read`` (its ``routers/design_cards.py``).
DESIGNS_PATH = "/api/v1/design-cards"
#: Searches one account may start per minute (typing in the dialog asks as it goes).
SEARCHES_PER_MINUTE = 60
#: How many designs the dialog shows at once.
LIMIT = 20
#: The width nexdesign draws the picture in (the card shows at most 800 pixels, ``linkpreview.PICTURE_EDGE``), and the
#: width of the small pictures in the dialog.
PICTURE_WIDTH = 800
THUMB_WIDTH = 240
#: The largest picture taken from nexdesign.
MAX_PICTURE = 8 * 1024 * 1024
MAX_NAME = 200
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class DesignsError(Exception):
    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status

    def http(self) -> Exception:
        return error(self.code, self.message, self.status)


def _refused(code: str) -> DesignsError:
    """What a refusal of the module means for a member."""
    if code == "not_connected":
        return DesignsError("nexdesign_not_connected", "nexdesign is not connected.", 409)
    if code == "unreachable":
        return DesignsError("nexdesign_unreachable", "nexdesign cannot be reached right now.", 502)
    return DesignsError("nexdesign_refused", "nexdesign does not take the connection any more.", 409)


def _gone() -> DesignsError:
    return DesignsError("design_gone", "nexdesign has no such design for nexnotes.", 404)


def _call(account_id: int, path: str, params: dict[str, Any] | None = None) -> Any:
    """``GET <nexdesign><path>`` over the account's connection, in a session of its own (the module keeps the
    connection's state). Only ``GET``: nothing here can change a design. The JSON of a 200; ``None`` for a 404;
    ``DesignsError`` for everything else."""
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
        # A connection made without designs.read (another version of nexdesign).
        raise DesignsError("nexdesign_purpose_missing", "nexdesign does not let nexnotes read designs.", 409)
    if answer.status != 200 or not isinstance(answer.data, dict):
        raise DesignsError("nexdesign_unreachable", "nexdesign cannot be reached right now.", 502)
    return answer.data


def connection(db: Session, account_id: int) -> Any:
    """The account's connection with nexdesign through the module, or ``None``."""
    from .verbinden_store import VerbindenStore

    return VerbindenStore(db).connection(account_id, PARTNER)


def _base(db: Session, account: Account) -> str:
    found = connection(db, account.id)
    if found is None:
        raise _refused("not_connected")
    return str(found.partner_base).rstrip("/")


def _text(value: Any, limit: int) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _open(base: str, path: Any) -> str | None:
    """The design in nexdesign: only a path there, put behind the connection's address."""
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or len(path) > 300:
        return None
    return base + path


def design_of(raw: Any, base: str) -> dict[str, Any] | None:
    """A design as nexdesign sent it, cut to what nexnotes shows (V67); ``None`` for anything that is no design."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not _ID.match(raw["id"]):
        return None
    return {
        "id": raw["id"],
        "name": _text(raw.get("name"), MAX_NAME),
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
    """The designs the connection may read whose name or words hold the words, the ones changed last first without
    words."""
    base = _base(db, account)
    if not _search_allowed(account.id, time.monotonic()):
        raise DesignsError("slow_down", "Too many searches; wait a moment.", 429)
    words = " ".join(words.split())[:200]
    answer = _call(account.id, DESIGNS_PATH, {"q": words, "limit": str(LIMIT)}) or {}
    found = [design for design in (design_of(raw, base) for raw in answer.get("designs") or []) if design]
    return {"designs": found, "more": bool(answer.get("more"))}


def _picture(account: Account, design_id: str, width: int) -> bytes:
    """The JPEG of the design's first page, as nexdesign draws it now."""
    if not _ID.match(design_id or ""):
        raise _gone()
    answer = _call(account.id, f"{DESIGNS_PATH}/{design_id}/picture", {"width": str(width)})
    if answer is None:
        raise _gone()
    data = answer.get("data")
    if answer.get("type") != "image/jpeg" or not isinstance(data, str) or len(data) > MAX_PICTURE * 4 // 3 + 4:
        raise DesignsError("design_picture_unreadable", "nexdesign sent no picture nexnotes can read.", 502)
    try:
        return base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise DesignsError("design_picture_unreadable", "nexdesign sent no picture nexnotes can read.", 502) from None


def thumb(db: Session, account: Account, design_id: str) -> bytes:
    """A small picture for the dialog, drawn anew here (nothing but its pixels). Never kept."""
    from . import linkpreview

    _base(db, account)
    pixels = linkpreview.redraw(_picture(account, design_id, THUMB_WIDTH))
    if pixels is None:
        raise DesignsError("design_picture_unreadable", "nexdesign sent no picture nexnotes can read.", 502)
    return pixels


# --- Putting in, taking a new picture -------------------------------------------------------------------------------


def put(db: Session, account: Account, note_id: str, design_id: str, href: str | None = None) -> dict[str, Any]:
    """A design into a note the account may write, or a new picture of one in it (``href``: the card's design
    address, "Auffrischen"): the attributes of the link card (``linkPreview``) the browser puts into the text. The
    picture is an attachment of the note; without room for it the card shows the name only."""
    from . import attachments, linkpreview

    note = notes.note_for(db, account, note_id, write=True)
    if note.locked:
        # A locked note's text is its owner's alone; nexdesign is never asked about it.
        raise DesignsError("note_locked", "A locked note takes no designs.", 409)
    base = _base(db, account)
    if href is not None:
        known = doc_designs.design_of(href)
        if known is None or known[1] != design_id:
            raise DesignsError("invalid_input", "The input is not valid.", 422)
        if known[0].rstrip("/").lower() != base.lower():
            # A design of another nexdesign than the one connected is not read over this connection.
            raise DesignsError("design_elsewhere", "The design is in another nexdesign than the one connected.", 409)
    if not _ID.match(design_id or ""):
        raise _gone()
    answer = _call(account.id, DESIGNS_PATH, {"id": [design_id]}) or {}
    found = [design for design in (design_of(raw, base) for raw in answer.get("designs") or []) if design]
    design = next((one for one in found if one["id"] == design_id), None)
    if design is None:
        raise _gone()
    pixels = linkpreview.redraw(_picture(account, design_id, PICTURE_WIDTH))
    image = None
    if pixels is not None and attachments.has_room(db, note.owner_id, len(pixels)):
        image = attachments.store_bytes(db, note.id, note.owner_id, attachments.LINK_PICTURE,
                                        design["name"] or doc_designs.SITE, pixels).id
    db.commit()
    at = int(datetime.now(UTC).timestamp() * 1000)
    logger.info("A design from nexdesign went into a note again=%s picture=%s", href is not None, image is not None)
    return {"href": doc_designs.design_href(base, design_id, at), "title": design["name"] or None,
            "site": doc_designs.SITE, "description": None, "image": image}
