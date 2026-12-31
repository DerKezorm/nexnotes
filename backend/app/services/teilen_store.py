"""The shared module teilen (``vendor/nexteilen``) over nexnotes' own tables: a note or a folder is the thing,
``shares`` holds who has it at which level, ``read_links`` the link for guests (a note's read link, NOTES-13 AC-9),
the accounts are the people.

- **Levels:** ``read`` and ``edit`` for notes and folders (``write`` up to 1.2.1, moved at the start by
  ``shares.migrate``). No ``manage``: only the owner shares, whoever a thing is shared with cannot pass it on (AC-11).
- **Not shareable:** the inbox and a locked note (NOTES-16, EC-3) offer no level (``share_not_shareable``).
- **Inheritance stays nexnotes' rule:** a share of a folder reaches everything in it and below (AC-2); the module sees
  only the shares of the thing itself. ``shares.note_right`` and ``shares.shared_select`` keep answering who sees what.
- **Link for guests:** only notes, while the operator allows read links (``share_links``). The token is sealed with
  the server's key since 1.3.0, so the same address can be copied again; a link of before has only its hash and keeps
  working (the dialog says its address cannot be shown and offers "New address"). The page stays ``/l/<token>``.

Sharing, changing and ending keep what they did before (the notice "… ist nicht mehr da", the member's pins of what it
no longer sees go, open editors check their right again); the module adds the mail "X hat Y mit dir geteilt" and the
people of the server with their pictures, never their addresses."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from datetime import UTC, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import FOLDER_INBOX, Account, Folder, Note
from ..models_shares import EDIT, NEVER, READ, WRITE, ReadLink, Share, ShareNotice
from ..security import account_out, decrypt_secret, encrypt_secret
from ..vendor import nexpost, nexteilen
from . import settings_service

logger = logging.getLogger("nexnotes.shares")

NOTE = "note"
FOLDER = "folder"
KINDS = (NOTE, FOLDER)
LEVELS = (nexteilen.READ, nexteilen.EDIT)
#: The context the read link's token is sealed with (a token sealed for something else does not open here).
TOKEN_CONTEXT = "read-link"
#: Where the mail's button leads: the note in "Alle Notizen", the folder in "Mit mir geteilt".
LINKS = {NOTE: "/notes/{id}", FOLDER: "/shared/folder/{id}"}
_UNTITLED = {"de": "Ohne Titel", "en": "Untitled", "fr": "Sans titre", "es": "Sin título"}


def _text_id(text: str) -> str:
    """The id of a note or folder from a route: nexnotes' ids are text (at most 36 characters)."""
    if not text or len(text) > 36:
        raise ValueError(text)
    return text


def configure() -> None:
    nexteilen.configure(nexteilen.AppConfig(
        app_name="nexnotes",
        kinds=(
            nexteilen.Kind(NOTE, levels=LEVELS, guest=True, thing_id=_text_id,
                           phrase={"de": "die Notiz „{name}“", "en": "the note “{name}”", "fr": "la note « {name} »",
                                   "es": "la nota «{name}»"}),
            nexteilen.Kind(FOLDER, levels=LEVELS, guest=False, thing_id=_text_id,
                           phrase={"de": "den Ordner „{name}“", "en": "the folder “{name}”",
                                   "fr": "le dossier « {name} »", "es": "la carpeta «{name}»"}),
        ),
        guest_path=lambda kind, token: f"/l/{token}",
    ))


def share_mail_of(account: Account) -> bool:
    """Whether the account wants the mail "X hat Y mit dir geteilt" (teilen 0.1.3, decision 8): on until the person
    switches it off under My account › Notifications (``preferences["share_mail"]``, only what it chose)."""
    chosen = account.preferences if isinstance(account.preferences, dict) else {}
    return chosen.get("share_mail") is not False


def level_of(stored: str) -> str:
    """A share's level by the module's names: ``write`` of a database of before is ``edit``."""
    return EDIT if stored in (EDIT, WRITE) else READ


def old_level(level: str) -> str:
    """A level as the clients of before read it (the app's routes of contract 0.6, the app's sync, ``/api/v1``,
    MCP): ``edit`` is ``write``."""
    return WRITE if level in (EDIT, WRITE) else READ


def server_zone() -> tzinfo:
    """The server's time zone (``TZ`` of the container), else UTC: the last day of a read link ends at its midnight.
    nexnotes keeps no time zone per account."""
    name = os.environ.get("TZ", "").strip().lstrip(":")
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            pass
    return UTC


def base_of(request: Request, db: Session) -> str:
    """Where nexnotes is reached: the public address, else the one of this request."""
    return settings_service.public_url(db) or str(request.base_url).rstrip("/")


class TeilenStore:
    """``nexteilen.Store`` inside one session. ``language``: the asking page's (only for the name of a note without a
    title)."""

    def __init__(self, db: Session, *, base: str = "", language: str = "") -> None:
        self.db = db
        self.base = base
        self.language = language
        self._post: Any = None
        #: Open editors check their right again once the change is committed (a lowered or ended share, AC-5).
        self._nudge = False

    # --- Things and shares --------------------------------------------------------------------------------------

    def _item(self, kind: str, thing_id: Any) -> Note | Folder | None:
        if kind not in KINDS or not isinstance(thing_id, str) or len(thing_id) > 36:
            return None
        found = self.db.get(Note if kind == NOTE else Folder, thing_id)
        if found is None or found.deleted_at is not None:
            return None
        owner = self.db.get(Account, found.owner_id)
        # A deleted owner's notes and folders went for everybody (EC-4); a blocked owner's stay shared (EC-10).
        if owner is None or owner.deleted_at is not None:
            return None
        return found

    def thing(self, kind: str, thing_id: Any) -> nexteilen.Thing | None:
        from .shares import _hidden

        item = self._item(kind, thing_id)
        if item is None:
            return None
        if isinstance(item, Note):
            locked = _hidden(self.db, item.id)
            return nexteilen.Thing(kind=NOTE, id=item.id, name=item.title or self._untitled(), owner=item.owner_id,
                                   levels=() if locked else None, guest=not locked,
                                   link=LINKS[NOTE].format(id=item.id))
        return nexteilen.Thing(kind=FOLDER, id=item.id, name=item.name, owner=item.owner_id,
                               levels=() if item.kind == FOLDER_INBOX else None,
                               link=LINKS[FOLDER].format(id=item.id))

    def _untitled(self) -> str:
        return _UNTITLED.get(self.language[:2].lower(), _UNTITLED["en"])

    @staticmethod
    def _where(kind: str, thing_id: Any) -> Any:
        return Share.note_id == thing_id if kind == NOTE else Share.folder_id == thing_id

    def shares(self, kind: str, thing_id: Any) -> list[nexteilen.Share]:
        if kind not in KINDS:
            return []
        rows = self.db.scalars(select(Share).join(Account, Account.id == Share.account_id)
                               .where(self._where(kind, thing_id), Account.deleted_at.is_(None))
                               .order_by(Share.created_at, Share.id))
        return [nexteilen.Share(account=row.account_id, level=level_of(row.level), since=row.created_at)
                for row in rows]

    def set_share(self, kind: str, thing_id: Any, account: Any, level: str, change: nexteilen.Change) -> None:
        item = self._item(kind, thing_id)
        if item is None:
            return
        row = self.db.scalar(select(Share).where(Share.account_id == int(account), self._where(kind, item.id)))
        if row is None:
            self.db.add(Share(owner_id=item.owner_id, account_id=int(account), level=level,
                              note_id=item.id if kind == NOTE else None, folder_id=item.id if kind == FOLDER else None))
        else:
            # Editing became reading: open editors start again with the right they have now (AC-5).
            self._nudge = self._nudge or (level_of(row.level) == EDIT and level == READ)
            row.level = level
        logger.info("Shared kind=%s id=%s with=%s level=%s", kind, item.id, account, level)

    def remove_share(self, kind: str, thing_id: Any, account: Any, change: nexteilen.Change) -> None:
        from .shares import _drop_pins, _title_of

        item = self._item(kind, thing_id)
        if item is None:
            # Left from the trash (the module's way for a thing ``thing`` no longer gives, since teilen 0.1.1): the
            # person's share goes as before the module, nothing else of the note or folder is touched.
            if not change.left or kind not in KINDS or not isinstance(thing_id, str) or len(thing_id) > 36:
                return
            row = self.db.scalar(select(Share).where(Share.account_id == int(account), self._where(kind, thing_id)))
            if row is None:
                return
            self.db.delete(row)
            self.db.flush()
            _drop_pins(self.db, int(account))
            self._nudge = True
            logger.info("Sharing ended kind=%s id=%s with=%s left=True (in the trash)", kind, thing_id, account)
            return
        row = self.db.scalar(select(Share).where(Share.account_id == int(account), self._where(kind, item.id)))
        if row is None:
            return
        self.db.delete(row)
        if not change.left:
            # Taken back by the owner: "… ist nicht mehr da: <Name> hat das Teilen beendet" (AC-5); leaving leaves none.
            owner = self.db.get(Account, item.owner_id)
            self.db.add(ShareNotice(account_id=int(account), reason="ended", kind=kind, title=_title_of(item)[:120],
                                    owner_name=((owner.display_name or owner.name) if owner else "")[:80]))
        self.db.flush()
        _drop_pins(self.db, int(account))
        self._nudge = True
        logger.info("Sharing ended kind=%s id=%s with=%s left=%s", kind, item.id, account, change.left)

    # --- People -----------------------------------------------------------------------------------------------

    @staticmethod
    def _person(row: Account) -> nexteilen.Person:
        gone = account_out(row)
        picture = ""
        if row.avatar_at is not None and not gone:
            # The page and a device ask the same way (``/api/avatars`` takes a device's token too).
            picture = f"/api/avatars/{row.id}?v={row.avatar_at.isoformat()}"
        return nexteilen.Person(id=row.id, name=row.display_name or row.name, picture=picture, blocked=gone)

    def people(self) -> list[nexteilen.Person]:
        return [self._person(row) for row in self.db.scalars(select(Account).where(Account.deleted_at.is_(None)))]

    def person(self, account: Any) -> nexteilen.Person | None:
        row = self.db.get(Account, int(account)) if str(account).isdigit() and len(str(account)) <= 18 else None
        return self._person(row) if row is not None else None

    def person_by_address(self, address: str) -> nexteilen.Person | None:
        rows = self.db.scalars(select(Account).where(func.lower(Account.email) == address.strip().lower(),
                                                     Account.deleted_at.is_(None))).all()
        return self._person(rows[0]) if len(rows) == 1 else None

    # --- The link for guests (a note's read link) -------------------------------------------------------------

    @staticmethod
    def _link(row: ReadLink) -> nexteilen.GuestLink:
        endless = row.expires_at >= NEVER
        return nexteilen.GuestLink(token_hash=row.token_hash, sealed=row.token_enc or "", since=row.created_at,
                                   expires_at=None if endless else row.expires_at,
                                   expires_on="" if endless else (row.expires_on or ""), by=row.owner_id)

    def guest_link(self, kind: str, thing_id: Any) -> nexteilen.GuestLink | None:
        if kind != NOTE:
            return None
        row = self.db.scalar(select(ReadLink).where(ReadLink.note_id == thing_id))
        return self._link(row) if row is not None else None

    def save_guest_link(self, kind: str, thing_id: Any, link: nexteilen.GuestLink) -> None:
        note = self._item(NOTE, thing_id) if kind == NOTE else None
        if note is None:
            return
        row = self.db.scalar(select(ReadLink).where(ReadLink.note_id == note.id))
        if row is None:
            row = ReadLink(note_id=note.id, owner_id=note.owner_id)
            if link.since is not None:
                row.created_at = link.since
            self.db.add(row)
        row.token_hash, row.token_enc = link.token_hash, link.sealed
        row.expires_at = link.expires_at or NEVER
        row.expires_on = link.expires_on if link.expires_at is not None else ""
        logger.info("Read link kept note=%s until=%s", note.id, row.expires_on or "revoked")

    def remove_guest_link(self, kind: str, thing_id: Any) -> None:
        row = self.db.scalar(select(ReadLink).where(ReadLink.note_id == thing_id)) if kind == NOTE else None
        if row is not None:
            self.db.delete(row)
            logger.info("Read link revoked note=%s", row.note_id)

    def guest_link_by_hash(self, token_hash: str) -> tuple[str, Any, nexteilen.GuestLink] | None:
        row = self.db.scalar(select(ReadLink).where(ReadLink.token_hash == token_hash))
        return (NOTE, row.note_id, self._link(row)) if row is not None else None

    def guest_links_allowed(self) -> bool:
        return bool(settings_service.get(self.db, "share_links"))

    def seal(self, text: str) -> str:
        return encrypt_secret(text, TOKEN_CONTEXT)

    def unseal(self, sealed: str) -> str:
        return decrypt_secret(sealed, TOKEN_CONTEXT)

    def time_zone(self, account: Any) -> tzinfo:
        return server_zone()

    def base_url(self) -> str:
        return self.base

    # --- Mail ---------------------------------------------------------------------------------------------------

    def share_mail(self, account: Any) -> bool:
        row = self.db.get(Account, account)
        return True if row is None else share_mail_of(row)

    def _post_store(self) -> Any:
        from .post_store import PostStore

        self._post = self._post or PostStore(self.db)
        return self._post

    def notify(self, account: Any) -> Any:
        return nexpost.app_letters.recipient(self._post_store(), account)

    def send(self, letter: Any) -> None:
        nexpost.outbox.queue(self._post_store(), letter)

    def commit(self) -> None:
        self.db.commit()
        if self._nudge:
            from . import notes

            self._nudge = False
            notes.nudge_all()


def request_store(request: Request) -> Iterator[TeilenStore]:
    """The dependency of the module's routes: a store over a session of its own, with the server's address."""
    from ..db import SessionLocal

    with SessionLocal() as db:
        yield TeilenStore(db, base=base_of(request, db), language=request.headers.get("accept-language", ""))


def viewer_of(account: Account) -> nexteilen.Viewer:
    return nexteilen.Viewer(id=account.id, operator=account.role == "operator", language=account.language or "")

