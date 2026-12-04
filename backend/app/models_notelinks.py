"""Links between notes (NOTES-33): which note links to which, as the server read it from the text.

A link is the mark ``link`` with the address of a note (``notedoc/notelinks.py``); nothing else in the document says
so. This table is what the server read, one row per note, target and anchor, kept in step by ``services/notelinks.py``
whenever ``Note.text`` follows the document. It answers the links to a note (AC-5) and whose link texts follow a new
title (AC-6) without reading every note.
"""

from __future__ import annotations

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class NoteLink(Base):
    """Links from one note to another note (or a heading of it)."""

    __tablename__ = "note_links"
    __table_args__ = (Index("ix_note_links_target", "target_id"),)

    note_id: Mapped[str] = mapped_column(ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True)
    #: The note linked to; no key of its own: the note may be gone (the link then says so, AC-7).
    target_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    #: The heading linked to, "" for the note itself.
    anchor: Mapped[str] = mapped_column(String(200), primary_key=True, default="")
    #: How often the note links there.
    count: Mapped[int] = mapped_column(Integer, default=1)
