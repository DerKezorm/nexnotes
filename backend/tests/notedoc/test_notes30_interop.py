"""NOTES-30 AC-10: a note with contacts from nexfolk stays a note of format "nexnotes-doc 1" for every reader.

A contact is a link and a link card to its contact address (``notedoc/contacts.py``), nothing the format did not know
before. The fixture ``contact`` (``interop/cases.mjs``) holds both; the browser and the server read it like every other
case (``test_notes12_interop``). Here: the server keeps both through its cleaning and its Markdown, and the published
iPhone app (its own bundle of the format, ``nexnotes-ios``) opens the note editable and keeps both contacts through an
edit (``interop/check-ios.mjs``; skipped where the app's repository or Node is not next to this one).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app.notedoc import contacts as doc_contacts
from app.notedoc import doc as notedoc
from app.notedoc.markdown import from_markdown, to_markdown, to_plain

FIXTURES = Path(__file__).resolve().parent / "fixtures"
INTEROP = Path(__file__).resolve().parents[3] / "interop"
#: The format bundle the iPhone app ships (``tools/notedoc.sh`` in nexnotes-ios builds it from the same schema).
BUNDLE = Path(os.environ.get("NEXNOTES_IOS_BUNDLE") or INTEROP.parents[1] / "nexnotes-ios" / "app" / "NotesCore"
              / "Sources" / "NotesCore" / "Resources" / "notedoc.js")


def _fixture() -> tuple[bytes, dict]:
    return (FIXTURES / "contact.bin").read_bytes(), json.loads((FIXTURES / "contact.json").read_text("utf-8"))


def test_notes30_ac10_the_server_reads_and_keeps_the_contacts_the_browser_wrote():
    update, expected = _fixture()
    doc = notedoc.load(update)
    assert notedoc.to_json(doc) == expected["doc"]
    cleaned = notedoc.clean_doc(notedoc.to_json(doc))
    assert cleaned == expected["doc"]
    assert doc_contacts.contact_refs(doc) == ["C0nt4ctR3f3r3nc3_00001", "C0nt4ctR3f3r3nc3_00002"]
    # Written by the server again, the same document.
    again = notedoc.from_json(cleaned)
    assert notedoc.to_json(again) == expected["doc"]
    # Markdown keeps the name's contact address; the card comes back as the name (EC-6), still a contact.
    back = from_markdown(to_markdown(doc))
    assert doc_contacts.contact_refs(back) == ["C0nt4ctR3f3r3nc3_00001", "C0nt4ctR3f3r3nc3_00002"]
    assert to_plain(doc).splitlines() == ["Ruf Cleo Example an.", "Cleo Example"]


def _ready() -> str | None:
    node = shutil.which("node")
    if node is None or not (INTEROP / "node_modules" / "yjs").is_dir() or not BUNDLE.is_file():
        return None
    return node


@pytest.mark.skipif(_ready() is None, reason="Node, the interop packages or the iPhone app's bundle are missing")
def test_notes30_ac10_the_published_iphone_app_edits_the_note_and_keeps_its_contacts():
    node = _ready()
    assert node is not None
    done = subprocess.run([node, "check-ios.mjs", str(BUNDLE), str(FIXTURES / "contact.bin")], cwd=INTEROP,
                          capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {"readOnly": False, "unknown": [], "contacts": 2}
