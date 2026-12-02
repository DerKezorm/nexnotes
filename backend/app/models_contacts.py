"""Contacts from nexfolk in notes (NOTES-30): what the server keeps beside the contact address in the note.

The note holds the contact as a link to its contact address (``notedoc/contacts.py``): the contact's page in nexfolk
and, in the fragment, the reference below. The reference alone opens nothing. The server keeps who put the contact in
(their connection with nexfolk reads it, for everyone who sees the note), which contact of nexfolk it is, the name
and the photo as they were read last (shown while nexfolk cannot be reached), and the notes the reference may be read
in: the note it was put into, any other note its owner opened with it inside (EC-2), and the notes it was carried
into by somebody who could see it (a copy of a note or a folder, pasted by hand; decision of 02.12.2026).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, utcnow


class NoteContact(Base):
    """One contact put into a note, under its reference."""

    __tablename__ = "note_contacts"

    #: The reference in the contact address (22 characters of base64url).
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    #: Who put it in: their connection with nexfolk reads it. Goes with their account.
    owner_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    #: The contact's id in nexfolk.
    contact_id: Mapped[str] = mapped_column(String(64))
    #: The name and the photo (a small WebP drawn here) as read last: what shows while nexfolk cannot be reached.
    name: Mapped[str] = mapped_column(String(200), default="")
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, default=None)
    #: nexfolk's tag of the photo that was read: a new one fetches the photo again.
    photo_tag: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True, default=None)


class NoteContactNote(Base):
    """A note a reference may be read in (EC-2)."""

    __tablename__ = "note_contact_notes"

    ref: Mapped[str] = mapped_column(ForeignKey("note_contacts.id", ondelete="CASCADE"), primary_key=True)
    note_id: Mapped[str] = mapped_column(ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True, index=True)
    #: Who carried the reference into this note, when it was not its owner: the account that copied a note with it or
    #: pasted it here while it could see it in another note. Empty for the owner's own (put in, opened). The details
    #: show here only while that account may see this note and a note where the reference shows (``contacts``).
    #: No foreign key (a column added to existing databases cannot have one): an account that is gone counts as none.
    via_id: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
