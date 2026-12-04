"""Copying a branch of folders (NOTES-29): a folder with every folder below it, each with its name, symbol, colour and
order, as a new folder with a name of its own beside the original; with "Notizen mitkopieren" the notes in it too.

**Whose.** The copy is always the copier's: an own folder is copied beside itself, a folder somebody shared (and any
folder below it the copier may read) at the top of the copier's folders, never into the other's tree (AC-6). Shares
never come along, neither of the folders nor of the notes (AC-7).

**What of the notes.** The text as it is now (an open editor's last state included), title, symbol, colour, paper and
where they came from; a new document with no history, made now (AC-4). A locked note (NOTES-16) cannot be read by the
server: it stays behind and the answer counts it (EC-3). Notes in the trash stay behind as well.

**Attachments** are not shared between original and copy (AC-5): every attachment a copied note names and the copier
may open becomes a new attachment of the copy, with its own files (the file, its view, its preview) and the text read
from it; the copy's blocks name the new ids. Deleting the copy for good therefore takes only its own files, and
deleting the original never takes the copy's. The copy counts against the copier's storage: when it does not fit,
nothing is copied (EC-4).

**All or nothing.** The notes are read first, then folders, notes and attachments are written in one transaction
under the folders' write lock; files are copied before the commit and removed again when it fails (EC-5). Limits:
``MAX_FOLDERS`` folders and ``MAX_NOTES`` notes at once (EC-6).
"""

from __future__ import annotations

import logging
import os
import secrets
import shutil
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..errors import error
from ..models import FOLDER_INBOX, FOLDER_NORMAL, Account, Folder, Note, new_uuid, utcnow
from ..models_attachments import Attachment
from ..models_ocr import OCR_DONE, OCR_FAILED, AttachmentOcr, AttachmentText
from ..notedoc import doc as notedoc
from ..notedoc.markdown import to_plain
from ..notedoc.notelinks import note_href, note_link, relinked
from ..notedoc.room import Access
from . import attachments, contacts, folders, notes

logger = logging.getLogger("nexnotes.folders")

#: The most folders one copy makes (the source and everything below it).
MAX_FOLDERS = 500
#: The most notes one copy takes along.
MAX_NOTES = 1000
#: The attributes of a block that may name an attachment (``notedoc.doc._named_ids``).
_NAMING_ATTRS = ("id", "data", "transcript", "image")
_SUFFIXES = ("", attachments.VIEW, attachments.THUMB)


@dataclass
class _Source:
    """What is copied, read before anything is written."""

    root: Folder
    #: Every folder of the branch, a parent before its children.
    folders: list[Folder]
    #: Notes to copy: the row and its document as it is now (title, ProseMirror JSON).
    notes: list[tuple[Note, str, dict[str, Any]]] = field(default_factory=list)
    locked: int = 0


def _not_found() -> Exception:
    return error("not_found", "Not found.", 404)


def _branch(db: Session, account: Account, folder_id: str) -> tuple[Folder, list[Folder]]:
    """The folder and every living folder below it the account may read, a parent before its children."""
    root = db.get(Folder, folder_id) if 0 < len(folder_id) <= 36 else None
    if notes.folder_right(db, account, root) not in (Access.READ, Access.WRITE):
        raise _not_found()
    assert root is not None
    if root.kind == FOLDER_INBOX:
        raise error("inbox_fixed", "The inbox cannot be copied as a folder.")
    rows = db.scalars(select(Folder).where(Folder.owner_id == root.owner_id, Folder.deleted_at.is_(None),
                                           Folder.kind == FOLDER_NORMAL)).all()
    children: dict[str | None, list[Folder]] = {}
    for row in rows:
        children.setdefault(row.parent_id, []).append(row)
    found: list[Folder] = []
    queue = [root]
    seen: set[str] = set()
    while queue:
        current = queue.pop(0)
        if current.id in seen:
            continue
        seen.add(current.id)
        if current is not root and notes.folder_right(db, account, current) not in (Access.READ, Access.WRITE):
            continue
        found.append(current)
        if len(found) > MAX_FOLDERS:
            raise error("folder_copy_too_large", f"A copy takes at most {MAX_FOLDERS} folders at once.", 422,
                        maximum=MAX_FOLDERS)
        queue.extend(children.get(current.id, []))
    return root, found


def _notes_of(db: Session, account: Account, branch: list[Folder]) -> tuple[list[Note], int]:
    """The notes of the branch the account may read, and how many of them are locked (they stay behind)."""
    ids = [folder.id for folder in branch]
    rows = db.scalars(select(Note).where(Note.folder_id.in_(ids), Note.deleted_at.is_(None))
                      .order_by(Note.created_at, Note.id)).all()
    readable = [row for row in rows if notes.access_to(db, account, row) in (Access.READ, Access.WRITE)]
    locked = sum(1 for row in readable if row.locked or notes.busy(db, row.id))
    kept = [row for row in readable if not row.locked and not notes.busy(db, row.id)]
    if len(kept) > MAX_NOTES:
        raise error("folder_copy_too_large", f"A copy takes at most {MAX_NOTES} notes at once.", 422,
                    maximum=MAX_NOTES)
    return kept, locked


def check(db: Session, account: Account, folder_id: str, name: str) -> str:
    """The cleaned name of the copy, every refusal said before anything is read or written."""
    clean = folders.checked_name(name)
    root, _branch_rows = _branch(db, account, folder_id)
    parent = root.parent_id if root.owner_id == account.id else None
    if folders._name_taken(folders._siblings(db, account.id, parent), clean):
        raise folders._refuse_taken(clean)
    return clean


async def _read(account: Account, folder_id: str, with_notes: bool) -> _Source:
    with SessionLocal() as db:
        root, branch = _branch(db, account, folder_id)
        rows, locked = _notes_of(db, account, branch) if with_notes else ([], 0)
        db.expunge_all()
    source = _Source(root=root, folders=branch, locked=locked)

    def read(doc: Any) -> tuple[str, dict[str, Any]]:
        return notedoc.title_of(doc), notedoc.to_json(doc)

    for row in rows:
        try:
            title, body = await notes.change(row.id, read)
        except Exception as exc:  # noqa: BLE001 - locked meanwhile, or gone: it stays behind like a locked one
            logger.info("A note stayed behind in a folder copy note=%s reason=%s", row.id, type(exc).__name__)
            source.locked += 1
            continue
        source.notes.append((row, title, body))
    return source


def _renamed(node: Any, mapping: dict[str, str]) -> Any:
    """The document with every attachment it names under its new id."""
    if isinstance(node, list):
        return [_renamed(child, mapping) for child in node]
    if not isinstance(node, dict):
        return node
    out = {key: _renamed(value, mapping) for key, value in node.items() if key != "attrs"}
    attrs = node.get("attrs")
    if isinstance(attrs, dict):
        out["attrs"] = {key: mapping.get(value, value) if key in _NAMING_ATTRS and isinstance(value, str) else value
                        for key, value in attrs.items()}
    elif "attrs" in node:
        out["attrs"] = attrs
    return out


def _copy_files(old_id: str, new_id: str, written: list[str]) -> None:
    for suffix in _SUFFIXES:
        source = attachments.path_of(old_id, suffix)
        if not source.exists():
            continue
        target = attachments.path_of(new_id, suffix)
        work = target.with_name(f"{attachments.WORK_PREFIX}{secrets.token_hex(8)}")
        shutil.copyfile(source, work)
        os.replace(work, target)
        written.append(new_id)


def _copy_text(db: Session, old_id: str, new_id: str) -> None:
    """What was read from the original (NOTES-11) goes with the copy; an attachment still being read is read anew."""
    state = db.get(AttachmentOcr, old_id)
    if state is None or state.state not in (OCR_DONE, OCR_FAILED):
        return
    target = db.get(AttachmentOcr, new_id)
    if target is None:
        target = AttachmentOcr(attachment_id=new_id)
        db.add(target)
    for column in ("state", "pages", "languages", "source", "error"):
        setattr(target, column, getattr(state, column))
    target.updated_at = utcnow()
    for page in db.scalars(select(AttachmentText).where(AttachmentText.attachment_id == old_id)):
        db.add(AttachmentText(attachment_id=new_id, page=page.page, state=page.state, text=page.text,
                              language=page.language, source=page.source, updated_at=page.updated_at))


def _write(account: Account, source: _Source, name: str) -> tuple[dict[str, Any], int, int, list[str]]:
    """Folders, notes and attachments in one transaction. Returns the new top folder, the numbers of folders and notes
    and the ids of the copied notes."""
    written: list[str] = []
    with SessionLocal() as db:
        try:
            folders._write_lock(db)
            account_row = db.get(Account, account.id)
            assert account_row is not None
            # Read again under the lock: whatever was read before may have changed meanwhile.
            root = db.get(Folder, source.root.id)
            if root is None or notes.folder_right(db, account_row, root) not in (Access.READ, Access.WRITE):
                raise _not_found()
            parent = root.parent_id if root.owner_id == account.id else None
            siblings = folders._siblings(db, account.id, parent)
            if folders._name_taken(siblings, name):
                raise folders._refuse_taken(name)

            # Attachments: the ones the copied notes name and the copier may open, with their size.
            wanted: dict[str, Attachment] = {}
            for _row, _title, body in source.notes:
                for found in notedoc.attachment_refs(body):
                    if found in wanted:
                        continue
                    row = db.get(Attachment, found)
                    if row is not None and row.kind != "sealed" and attachments.readable(db, account_row, row):
                        wanted[found] = row
            size = sum(row.stored or row.size or 0 for row in wanted.values())
            if size and not attachments.has_room(db, account.id, size):
                raise error("storage_limit_reached", "The copy does not fit into the storage of the account.", 507)

            # Folders: the top one with its new name beside the original, the rest as they are.
            made: dict[str, str] = {}
            for folder in source.folders:
                top = folder.id == source.root.id
                copy = Folder(id=new_uuid(), owner_id=account.id,
                              parent_id=parent if top else made.get(folder.parent_id or ""),
                              kind=FOLDER_NORMAL, name=name if top else folder.name,
                              icon=folder.icon or folders.DEFAULT_FOLDER_ICON, color=folder.color or "",
                              position=folders._position_at_end(siblings) if top else folder.position)
                if not top and copy.parent_id is None:
                    continue
                made[folder.id] = copy.id
                db.add(copy)
            db.flush()

            # Notes, each with its own attachments.
            mapping: dict[str, str] = {}
            copied: list[str] = []
            pairs: list[tuple[str, str]] = []
            now = utcnow()
            # Links between notes of the branch lead to their copies, links elsewhere stay (NOTES-33 AC-10).
            copies = {row.id: new_uuid() for row, _title, _body in source.notes if made.get(row.folder_id or "")}

            def to_copy(href: str) -> str | None:
                found = note_link(href)
                if found is None or found[0] not in copies:
                    return None
                return note_href(href, copies[found[0]], found[1])

            for row, title, body in source.notes:
                target = made.get(row.folder_id or "")
                if target is None:
                    continue
                body = relinked(body, to_copy)
                own = [found for found in notedoc.attachment_refs(body) if found in wanted]
                for found in own:
                    if found not in mapping:
                        mapping[found] = attachments.new_id()
                document = notedoc.new_doc(title, _renamed(body, mapping))
                note = Note(id=copies[row.id], owner_id=account.id, folder_id=target, title=title,
                            title_check=bool(row.title_check),
                            origin=row.origin or "", ydoc=document.get_update(), text=to_plain(document),
                            created_at=now, updated_at=now, updated_by_id=account.id,
                            paper=row.paper or notes.PAPERS[0], icon=row.icon or "", color=row.color or "")
                db.add(note)
                db.flush()
                for found in dict.fromkeys(own):
                    original = wanted[found]
                    new_id = mapping[found]
                    if db.get(Attachment, new_id) is not None:
                        continue
                    _copy_files(original.id, new_id, written)
                    db.add(Attachment(id=new_id, note_id=note.id, owner_id=account.id, uploaded_by=account.id,
                                      kind=original.kind, name=original.name, mime=original.mime,
                                      size=original.size, stored=original.stored, width=original.width,
                                      height=original.height, pages=original.pages,
                                      duration_ms=original.duration_ms, has_view=original.has_view,
                                      has_thumb=original.has_thumb, inline=original.inline,
                                      preview_failed=original.preview_failed, unref_at=now))
                    db.flush()
                    _copy_text(db, original.id, new_id)
                notes._written(db, note)
                copied.append(note.id)
                pairs.append((row.id, note.id))
            # Contacts from nexfolk show in the copies as in the originals (NOTES-30, decision of 02.12.2026).
            contacts.carry(db, pairs, account.id)
            db.commit()
        except BaseException:
            db.rollback()
            attachments._remove_files(written)
            raise
        top = db.get(Folder, made[source.root.id])
        assert top is not None
        return folders.view(top), len(made), len(copied), copied


async def duplicate(account: Account, folder_id: str, *, name: str, with_notes: bool) -> dict[str, Any]:
    """The copy of the folder ``folder_id`` named ``name``: ``folder`` (the new top folder as the tree shows it),
    ``folders`` (how many were made, the top one included), ``notes`` (copied) and ``left_locked`` (locked notes that
    stayed behind)."""
    import asyncio

    with SessionLocal() as db:
        clean = check(db, account, folder_id, name)
    source = await _read(account, folder_id, with_notes)
    top, made, copied, note_ids = await asyncio.to_thread(_write, account, source, clean)
    if note_ids:
        from . import search

        for note_id in note_ids:
            # The text read from its attachments belongs to the copy's search too (NOTES-9, NOTES-11).
            try:
                search.reindex(note_id)
            except Exception:  # noqa: BLE001 - the next write of the note indexes it anyway
                logger.warning("Indexing a copied note failed note=%s", note_id)
    logger.info("Folder copied folder=%s copy=%s folders=%s notes=%s left_locked=%s", folder_id, top["id"], made,
                copied, source.locked)
    return {"folder": top, "folders": made, "notes": copied, "left_locked": source.locked}
