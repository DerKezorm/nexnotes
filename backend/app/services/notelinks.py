"""Links from one note to another (NOTES-33): the table of who links where, the notes a link may lead to, the links to
a note, and link texts that follow a new title or heading.

**The table** ``note_links`` (``models_notelinks.py``) follows the text like the tags (``tags._follow_text`` reads the
stored document once for both): whenever ``Note.text`` is set, the links of that note are written anew. A locked note
(NOTES-16) has none: the server cannot read it (EC-3).

**Who sees what.** Lists (the search for a note, the links to a note) hold the notes the account may read, as tags and
search count them (``tags.visible``: own and shared, not in the trash, not locked). The state of a link's target is
told with the same right as opening the note (``notes.right_to``); a note the account may not see is ``hidden``
without a word of it (AC-7).

**Renaming** (AC-6): a new title of a note is noticed wherever it is set (``Note.title``); after the commit a worker
thread changes the link texts in every note that links to it, through the live room (``notes.change``), so an open
editor sees it at once. The server's own change: no author in the history, no notification (NOTES-14), and the note
of others or one the renamer may not write is changed too. One worker, one rename after the other, so that two
renames in a row end with the last title.
"""

from __future__ import annotations

import asyncio
import logging
import queue
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any

from sqlalchemy import delete, event, func, insert, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..errors import error
from ..models import FOLDER_INBOX, Account, Folder, Note
from ..models_notelinks import NoteLink
from ..notedoc import doc as notedoc
from ..notedoc.anchors import _text_of, heading_anchors
from ..notedoc.notelinks import SEPARATOR, Decide, note_href, note_link, note_links_in, rewrite
from ..notedoc.room import Access
from . import notes, tags

logger = logging.getLogger("nexnotes.notelinks")

#: The most notes the search for a note gives (AC-1).
MAX_FOUND = 50
#: The most targets asked about at once (AC-7).
MAX_TARGETS = 200
#: The most links to a note listed; the rest are counted (EC-6).
MAX_BACKLINKS = 50
#: Seconds a change through the room may take before the worker goes on.
CHANGE_TIMEOUT = 30.0


# --- Keeping the table in step ----------------------------------------------------------------------------------------


def write_links(db: Session, note_id: str, found: Counter[tuple[str, str]]) -> None:
    connection = db.connection()
    connection.execute(delete(NoteLink).where(NoteLink.note_id == note_id))
    rows = [{"note_id": note_id, "target_id": target, "anchor": anchor, "count": count}
            for (target, anchor), count in found.items() if count > 0]
    if rows:
        connection.execute(insert(NoteLink), rows)


def links_of(document: dict[str, Any]) -> Counter[tuple[str, str]]:
    return Counter((link.target_id, link.anchor or "") for link in note_links_in(document))


def follow_text(db: Session, note: Note, document: dict[str, Any] | None) -> None:
    """``tags._follow_text``: the text of ``note`` was set, ``document`` is what is stored now (``None`` when it could
    not be read). A locked note has no links the server knows of; an unreadable one keeps what was read before."""
    if note.locked:
        write_links(db, note.id, Counter())
    elif document is not None:
        write_links(db, note.id, links_of(document))


# --- Reading ------------------------------------------------------------------------------------------------------


def _iso(value: Any) -> str | None:
    return value.isoformat() if value else None


def _folder_names(db: Session, account: Account, rows: Iterable[Note]) -> dict[str, tuple[str, bool]]:
    """The name of each note's folder and whether it is an inbox, for the folders the account may look into: the
    folder of somebody else's note is only named when it is shared with the account."""
    wanted = {row.folder_id for row in rows if row.folder_id}
    out: dict[str, tuple[str, bool]] = {}
    for folder in db.scalars(select(Folder).where(Folder.id.in_(sorted(wanted)))):
        if folder.owner_id == account.id or notes.folder_right(db, account, folder) in (Access.READ, Access.WRITE):
            out[folder.id] = (folder.name, folder.kind == FOLDER_INBOX)
    return out


def find(db: Session, account: Account, q: str, limit: int = 20) -> list[dict[str, Any]]:
    """Notes the account may read whose title holds ``q`` (case and its spelling aside), newest change first (AC-1,
    AC-2); locked notes and those in the trash are not among them (EC-3)."""
    limit = max(1, min(MAX_FOUND, limit))
    query = select(Note).where(tags.visible(account.id))
    wanted = (q or "").strip()
    if wanted:
        from ..db import _fold

        query = query.where(func.nx_fold(Note.title).contains(_fold(wanted), autoescape=True))
    rows = list(db.scalars(query.order_by(Note.updated_at.desc(), Note.id).limit(limit)))
    names = _folder_names(db, account, rows)
    return [{
        "id": row.id,
        "title": row.title,
        "icon": row.icon or "",
        "color": row.color or "",
        "folder_id": row.folder_id,
        "folder_name": names.get(row.folder_id, ("", False))[0],
        # The inbox has no name of its own: the page names it in its language.
        "folder_inbox": names.get(row.folder_id, ("", False))[1],
        "updated_at": _iso(row.updated_at),
    } for row in rows]


def targets(db: Session, account: Account, ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """What became of the notes links lead to (AC-7): ``ok``, ``trash``, ``gone``, or ``hidden`` without anything
    else, not even the title. A locked note of the account's own is ``ok`` with ``locked`` (EC-3)."""
    out: dict[str, dict[str, Any]] = {}
    for note_id in dict.fromkeys(ids):
        note = db.get(Note, note_id) if 0 < len(note_id) <= 36 else None
        if note is None:
            out[note_id] = {"state": "gone"}
            continue
        if notes.right_to(db, account, note) == Access.NONE:
            out[note_id] = {"state": "hidden"}
            continue
        if note.deleted_at is not None:
            out[note_id] = {"state": "trash", "title": note.title}
            continue
        out[note_id] = {"state": "ok", "title": note.title, "icon": note.icon or "", "color": note.color or "",
                        "locked": bool(note.locked)}
    return out


def headings_of(document: dict[str, Any]) -> list[dict[str, Any]]:
    """The headings a link may lead to, in text order, each with its anchor (NOTES-32)."""
    out = []
    for node, anchor in heading_anchors(document):
        level = (node.get("attrs") or {}).get("level")
        out.append({"level": level if level in (1, 2, 3) else 1, "text": _text_of(node).strip(), "anchor": anchor})
    return out


async def headings(account: Account, note_id: str) -> list[dict[str, Any]]:
    """The headings of a note the account may read, as it is now (an open editor's last state included). Not for a
    note in the trash or a locked one: the server cannot read that (EC-3)."""
    with SessionLocal() as db:
        note = notes.note_for(db, account, note_id)
        if note.locked or notes.busy(db, note_id):
            raise error("not_found", "Not found.", 404)
    try:
        document = await notes.change(note_id, notedoc.to_json)
    except notedoc.FormatError:
        return []
    return headings_of(document)


def backlinks(db: Session, account: Account, note_id: str) -> dict[str, Any]:
    """The notes that link to ``note_id`` and the account may read, newest change first, at most ``MAX_BACKLINKS``;
    ``more`` counts the rest (AC-5, EC-6). The note itself is no link to itself here."""
    note = db.get(Note, note_id) if 0 < len(note_id) <= 36 else None
    if notes.right_to(db, account, note) == Access.NONE:
        raise error("not_found", "Not found.", 404)
    linking = select(NoteLink.note_id).where(NoteLink.target_id == note_id, NoteLink.note_id != note_id)
    where = (tags.visible(account.id), Note.id.in_(linking))
    total = int(db.scalar(select(func.count()).select_from(Note).where(*where)) or 0)
    rows = list(db.scalars(select(Note).where(*where).order_by(Note.updated_at.desc(), Note.id)
                           .limit(MAX_BACKLINKS)))
    return {
        "notes": [{"id": row.id, "title": row.title, "icon": row.icon or "", "color": row.color or "",
                   "folder_id": row.folder_id, "updated_at": _iso(row.updated_at)} for row in rows],
        "more": max(0, total - len(rows)),
    }


# --- Changing link texts and targets -----------------------------------------------------------------------------


def _linking(note_id: str, anchors: Iterable[str] | None = None, *, besides: str | None = None) -> list[str]:
    """The notes that link to ``note_id`` (to one of ``anchors`` when given), not locked."""
    with SessionLocal() as db:
        query = select(NoteLink.note_id).where(NoteLink.target_id == note_id)
        if anchors is not None:
            query = query.where(NoteLink.anchor.in_(sorted(set(anchors))))
        if besides is not None:
            query = query.where(NoteLink.note_id != besides)
        found = list(dict.fromkeys(db.scalars(query.order_by(NoteLink.note_id))))
        return [each for each in found if not notes.busy(db, each)]


def _title_decide(note_id: str, old: str, new: str) -> Decide:
    def decide(href: str, text: str) -> tuple[str | None, str | None] | None:
        target = note_link(href)
        if target is None or target[0] != note_id:
            return None
        if text == old:
            return None, new
        if text.startswith(old + SEPARATOR):
            return None, new + text[len(old):]
        # A text of the member's own stays (AC-6).
        return None
    return decide


async def anchors_moved(account: Account, note_id: str, moves: list[dict[str, str]]) -> int:
    """Headings of ``note_id`` got new anchors (renamed, NOTES-32 AC-6): links from every other note to an old anchor
    follow to the new one, and a link text ``<title> › <old heading>`` becomes ``<title> › <new heading>``. Returns how
    many notes changed. Needs the right to write ``note_id``; the notes changed may be anybody's (AC-6)."""
    with SessionLocal() as db:
        note = notes.note_for(db, account, note_id, write=True)
        title = note.title
    wanted: dict[str, dict[str, str]] = {}
    for move in moves:
        # Each link moves once: a chain of moves (a to b, b to c) is no reason to move it twice.
        if move["from"] and move["from"] != move["to"]:
            wanted.setdefault(move["from"], move)
    if not wanted:
        return 0

    def decide(href: str, text: str) -> tuple[str | None, str | None] | None:
        target = note_link(href)
        move = wanted.get(target[1] or "") if target is not None and target[0] == note_id else None
        if move is None:
            return None
        new_text = None
        if title and text == f"{title}{SEPARATOR}{move['old_text']}":
            new_text = f"{title}{SEPARATOR}{move['new_text']}"
        return note_href(href, note_id, move["to"] or None), new_text

    changed = 0
    for linking in await asyncio.to_thread(_linking, note_id, wanted, besides=note_id):
        try:
            if await notes.change(linking, lambda doc: rewrite(doc, decide)):
                changed += 1
        except notedoc.FormatError:
            logger.warning("A note of a newer format keeps its links note=%s", linking)
        except Exception as exc:  # noqa: BLE001 - locked meanwhile or gone: it stays as it is
            logger.info("Links of a note stayed note=%s reason=%s", linking, type(exc).__name__)
    logger.info("Links followed moved headings note=%s notes=%s", note_id, changed)
    return changed


# --- Renaming follows (AC-6) -------------------------------------------------------------------------------------

_RENAMED = "nexnotes_notelinks_renamed"
_queue: queue.Queue[tuple[str, str, str]] = queue.Queue()
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()


@event.listens_for(Note.title, "set", active_history=True)
def _title_set(target: Note, value: Any, old: Any, _initiator: Any) -> None:
    # A title that was there and is now another one; a title typed away to nothing leaves the links as they are.
    if not isinstance(old, str) or not isinstance(value, str) or not old or not value or old == value:
        return
    from sqlalchemy.orm import object_session

    session = object_session(target)
    if session is not None and target.id:
        session.info.setdefault(_RENAMED, []).append((target.id, old, value))


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    renamed = session.info.pop(_RENAMED, None)
    for item in renamed or []:
        _queue.put(item)
    if renamed:
        _start_worker()


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop(_RENAMED, None)


def _start_worker() -> None:
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="nexnotes-notelinks", daemon=True)
            _worker.start()


def _work() -> None:
    while True:
        note_id, old, new = _queue.get()
        try:
            follow_rename(note_id, old, new)
        except Exception:
            logger.exception("Links did not follow a new title note=%s", note_id)
        finally:
            _queue.task_done()


def settle() -> None:
    """Waits until every rename noticed so far has been followed (the tests)."""
    _queue.join()


def _loop_for(note_id: str) -> asyncio.AbstractEventLoop | None:
    """The event loop whose live room holds the note, else any running one (nexnotes runs one), else none."""
    running = [loop for loop in list(notes._rooms.keys()) if loop.is_running() and not loop.is_closed()]
    for loop in running:
        found = notes._rooms.get(loop)
        if found is not None and found.room_of(note_id) is not None:
            return loop
    return running[0] if running else None


def _in_room(note_id: str, edit: Callable[[Any], Any]) -> Any:
    """``notes.change`` from this thread, in the loop of the note's room, so that open editors get it at once."""
    loop = _loop_for(note_id)
    if loop is None:
        # No loop runs (no server around): nobody can have the note open.
        return asyncio.run(notes.change(note_id, edit))
    return asyncio.run_coroutine_threadsafe(notes.change(note_id, edit), loop).result(CHANGE_TIMEOUT)


def follow_rename(note_id: str, old: str, new: str) -> int:
    """In every note that links to ``note_id``: a link text that is exactly the old title becomes the new one, ``<old>
    › <heading>`` becomes ``<new> › <heading>``; a text of the member's own stays (AC-6). Returns how many notes
    changed."""
    decide = _title_decide(note_id, old, new)
    changed = 0
    for linking in _linking(note_id):
        try:
            if _in_room(linking, lambda doc: rewrite(doc, decide)):
                changed += 1
        except notedoc.FormatError:
            logger.warning("A note of a newer format keeps its links note=%s", linking)
        except Exception as exc:  # noqa: BLE001 - locked meanwhile, gone, or a room that did not answer
            logger.info("Links of a note stayed note=%s reason=%s", linking, type(exc).__name__)
    if changed:
        logger.info("Links followed a new title note=%s notes=%s", note_id, changed)
    return changed
