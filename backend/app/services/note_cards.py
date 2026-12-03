"""Notes for a board in nexcanvas (module verbinden 0.4.0, V66, purpose ``notes.read``): nexnotes is the host, nexcanvas
reads a note there and lays it on a board as a card with its origin (plan "Entwurf nexcanvas und nexnotes verbinden").

A note for a board names only ``id``, ``title``, ``text`` (plain text), ``checklist`` (each entry only ``text`` and
``checked``), ``folder`` (``name``, ``symbol``, ``color``), ``updated`` and ``open`` (the path that opens it here),
never attachments, shares or members. Only the notes the account sees in the folders the connection was given
(everything below them included, as a key limited to folders), alive, never a locked one. Nothing here writes: the
card on the board is a copy that is never written back (rule N1).

The text (``_lines``) leaves the checklists out (they come as ``checklist``) and every attachment (pictures, files,
drawings, recordings); a link card is its title, a contact from nexfolk its name, a board from nexcanvas the line
"Board: <title>" (rule N5: one level deep, never a picture in a picture).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import FOLDER_INBOX, Folder, Note, NoteUpdate
from ..notedoc import boards as doc_boards
from ..notedoc import doc as notedoc
from ..notedoc import edit
from ..notedoc import schema as s
from ..notedoc.contacts import reference_of
from . import search
from .apiaccess import Caller, visible_notes
from .schluessel_store import INBOX_NAMES

#: The purpose of a connection that reads notes here (nexcanvas).
PURPOSE = "notes.read"
#: Notes one answer names at most, by words or by id.
MAX_NOTES = 50
#: The most characters of the text and of one checklist entry, and the most entries.
MAX_TEXT = 4000
MAX_CHECK = 300
MAX_CHECKS = 100


def _inline(content: list[dict[str, Any]]) -> str:
    return "".join("\n" if node.get("type") == s.HARD_BREAK else str(node.get("text", "")) for node in content)


def _lines(blocks: list[dict[str, Any]]) -> list[str]:
    """The words of the blocks, one a line, without checklists and attachments (see the module's text)."""
    out: list[str] = []
    for block in blocks:
        kind = block.get("type")
        content = block.get("content") or []
        if kind in s.TEXTBLOCKS or kind == s.CODE_BLOCK:
            out.extend(_inline(content).split("\n"))
        elif kind == s.BLOCKQUOTE:
            out.extend(_lines(content))
        elif kind in (s.BULLET_LIST, s.ORDERED_LIST):
            for item in content:
                out.extend(_lines(item.get("content") or []))
        elif kind == s.TABLE:
            for row in content:
                cells = [" ".join(line for line in _lines(cell.get("content") or []) if line.strip())
                         for cell in row.get("content") or []]
                out.append("\t".join(cells))
        elif kind == s.LINK_PREVIEW:
            attrs = block.get("attrs") or {}
            if doc_boards.is_board_card(block):
                out.append(doc_boards.line_of(block))
            elif reference_of(attrs.get("href")):
                out.extend([attrs["title"]] if attrs.get("title") else [])
            else:
                out.extend([attrs.get("title") or attrs.get("href") or ""])
        # Checklists come as ``checklist``; pictures, files, drawings and recordings never leave.
    return out


def plain_text(document: dict[str, Any]) -> str:
    lines = [line.rstrip() for line in _lines(document.get("content") or [])]
    text = "\n".join(lines).strip("\n")
    return text[:MAX_TEXT]


def _document(db: Session, note: Note) -> Any:
    updates = list(db.scalars(select(NoteUpdate.update).where(NoteUpdate.note_id == note.id).order_by(NoteUpdate.id)))
    return notedoc.load(note.ydoc or None, updates)


def _place(folder: Folder | None, language: str) -> dict[str, str] | None:
    if folder is None:
        return None
    if folder.kind == FOLDER_INBOX:
        return {"name": INBOX_NAMES.get(language, INBOX_NAMES["en"]), "symbol": folder.icon or "inbox",
                "color": folder.color or ""}
    return {"name": folder.name, "symbol": folder.icon or "", "color": folder.color or ""}


def card_of(db: Session, note: Note, language: str) -> dict[str, Any]:
    """A note for a board, and nothing more (V66)."""
    doc = _document(db, note)
    tasks = edit.list_tasks(doc)
    return {
        "id": note.id,
        "title": notedoc.title_of(doc) or note.title,
        "text": plain_text(notedoc.to_json(doc)),
        "checklist": [{"text": task.text[:MAX_CHECK], "checked": task.checked} for task in tasks[:MAX_CHECKS]],
        "folder": _place(db.get(Folder, note.folder_id), language),
        "updated": note.updated_at.isoformat() if note.updated_at else None,
        "open": f"/notes/{note.id}",
    }


def _language(caller: Caller) -> str:
    account = caller.account
    return (account.language or account.browser_language or "en").split("-")[0].lower()


def _where(db: Session, caller: Caller) -> list[Any]:
    return [visible_notes(db, caller), Note.locked.is_not(True)]


def search_cards(db: Session, caller: Caller, words: str, limit: int) -> dict[str, Any]:
    """The notes that hold the words in their title or text, the ones changed last first; without words the ones
    changed last."""
    where = _where(db, caller)
    wanted = search.fold(" ".join(words.split())[:200]) if words.strip() else ""
    if wanted:
        where.append(or_(func.instr(func.nx_fold(Note.title), wanted) > 0,
                         func.instr(func.nx_fold(Note.text), wanted) > 0))
    rows = list(db.scalars(select(Note).where(*where).order_by(Note.updated_at.desc(), Note.id.desc())
                           .limit(limit + 1)))
    language = _language(caller)
    return {"notes": [card_of(db, note, language) for note in rows[:limit]], "more": len(rows) > limit}


def by_ids(db: Session, caller: Caller, ids: list[str]) -> dict[str, Any]:
    """These notes in that order, leaving out every one the connection does not reach (gone, in the trash, locked, in
    a folder not given): nexcanvas shows that as "gibt es nicht mehr" (N2)."""
    wanted = [found for found in dict.fromkeys(ids) if 0 < len(found) <= 36]
    if not wanted:
        return {"notes": [], "more": False}
    rows = {row.id: row for row in db.scalars(select(Note).where(*_where(db, caller), Note.id.in_(wanted)))}
    language = _language(caller)
    return {"notes": [card_of(db, rows[key], language) for key in wanted if key in rows], "more": False}


def one(db: Session, caller: Caller, note_id: str) -> dict[str, Any] | None:
    found = by_ids(db, caller, [note_id])["notes"]
    return found[0] if found else None
