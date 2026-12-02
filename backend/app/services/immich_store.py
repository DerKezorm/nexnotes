"""The shared module immich (``vendor/neximmich``, NOTES-31) over nexnotes' own tables and settings: "Aus Immich" beside
uploading.

- **The operator's settings** are ``immich_allowed`` (off on a new server) and ``immich_address`` in the settings; the
  right per account is ``Account.immich_allowed`` (konten 1.3.0, on until the operator takes it).
- **A person's connection** lies in ``immich_links``, sealed with the server's key in a context of the account (a value
  sealed for one account never opens for another); it goes with its account.
- **What nexnotes takes:** photos and videos, as the original (decisions 7 and 8), up to the operator's limit per file
  (``upload_max_mb``). A file taken goes the way of an upload (``POST /api/attachments``): the same right to write the
  note, the same id from the page, the same limit and storage, the same preparing in the worker (a picture drawn anew
  without place and camera data, ``.view`` and ``.thumb``). A locked note takes nothing (``note_locked``): its files are
  encrypted on the device, the server never sees them plain.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

from fastapi import Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..models import Account
from ..models_attachments import Attachment
from ..models_immich import ImmichLink
from ..security import decrypt_secret, encrypt_secret
from ..vendor import neximmich
from . import attachments, settings_service

#: What nexnotes takes from Immich: photos and videos, the original, no people.
CONFIG = neximmich.AppConfig(app_name="nexnotes", accepts=("image", "video"), forms=("original",), people=False,
                             logger_name="nexnotes.immich")


def configure() -> None:
    neximmich.configure(CONFIG)


def _context(account: Any) -> str:
    return f"immich|{int(account)}"


class ImmichStore:
    """``neximmich.Store`` inside one session."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # --- The operator -------------------------------------------------------------------------------------------

    def settings(self) -> neximmich.Settings:
        values = settings_service.get_all(self.db)
        return neximmich.Settings(address=str(values.get("immich_address") or ""),
                                  allowed=bool(values.get("immich_allowed")))

    def save_settings(self, settings: neximmich.Settings) -> None:
        settings_service.save(self.db, {"immich_address": settings.address, "immich_allowed": settings.allowed},
                              commit=False)

    def allowed(self, account: Any) -> bool:
        return bool(self.db.scalar(select(Account.immich_allowed).where(Account.id == account)))

    # --- The person's connection ---------------------------------------------------------------------------------

    def link(self, account: Any) -> str | None:
        return self.db.scalar(select(ImmichLink.sealed).where(ImmichLink.account_id == account))

    def save_link(self, account: Any, sealed: str) -> None:
        row = self.db.get(ImmichLink, account)
        if row is None:
            self.db.add(ImmichLink(account_id=account, sealed=sealed))
        else:
            row.sealed = sealed
        self.db.flush()

    def remove_link(self, account: Any) -> None:
        self.db.execute(delete(ImmichLink).where(ImmichLink.account_id == account))

    def links(self) -> int:
        return int(self.db.scalar(select(func.count()).select_from(ImmichLink)) or 0)

    def seal(self, account: Any, text: str) -> str:
        return encrypt_secret(text, _context(account))

    def unseal(self, account: Any, sealed: str) -> str:
        return decrypt_secret(sealed, _context(account))

    def time_zone(self, account: Any) -> str:
        # nexnotes keeps no time zone per account: the server's (``TZ`` of the container), as for read links.
        return os.environ.get("TZ", "").strip().lstrip(":")

    # --- Taking a file ------------------------------------------------------------------------------------------------

    def limit(self, viewer: neximmich.Viewer) -> int | None:
        return settings_service.upload_max_mb(self.db) * attachments.MB

    def _target(self, viewer: neximmich.Viewer, target: dict[str, Any]) -> tuple[Account, str, str]:
        account = self.db.get(Account, viewer.id)
        if account is None:
            raise attachments.AttachmentError("not_found", "Not found.", 404).http()
        return account, str(target.get("note_id") or "")[:36], str(target.get("id") or "")[:32]

    def admit(self, viewer: neximmich.Viewer, target: dict[str, Any], name: str, size: int | None) -> None:
        """Before anything is fetched: the checks of an upload (the right to write the note, a locked note, the id,
        the limit per file, the storage), so that nothing is loaded from Immich in vain."""
        account, note_id, attachment_id = self._target(viewer, target)
        try:
            started = attachments.begin(self.db, account, note_id, attachment_id, name, size)
        except attachments.AttachmentError as exc:
            raise exc.http() from exc
        if isinstance(started, attachments.Upload):
            attachments.release(started)

    def take(self, viewer: neximmich.Viewer, fetched: neximmich.Fetched, target: dict[str, Any]) -> dict[str, Any]:
        """The way of ``POST /api/attachments`` (``routers/attachments.py``) for a file at hand: ``target`` is the note
        and the attachment's id the page made (the block stands in the note already)."""
        account, note_id, attachment_id = self._target(viewer, target)
        started: attachments.Upload | Attachment | None = None
        try:
            started = attachments.begin(self.db, account, note_id, attachment_id, fetched.name, fetched.size)
            if isinstance(started, Attachment):
                return attachments.out(started)
            # The read transaction ends before the file is prepared (``finish`` opens a session of its own).
            self.db.rollback()
            work = attachments.receive_chunks(started, fetched.chunks())
            row, _new = attachments.finish(started, work)
        except attachments.AttachmentError as exc:
            raise exc.http() from exc
        finally:
            if isinstance(started, attachments.Upload):
                attachments.release(started)
        return attachments.out(row)

    def commit(self) -> None:
        self.db.commit()


def request_store(request: Request) -> Iterator[ImmichStore]:
    """The dependency of the module's routes: a store over a session of its own."""
    from ..db import SessionLocal

    with SessionLocal() as db:
        yield ImmichStore(db)


def viewer_of(account: Account) -> neximmich.Viewer:
    return neximmich.Viewer(id=account.id, operator=account.role == "operator", language=account.language or "")
