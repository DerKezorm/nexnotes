"""NOTES-33 EC-1: a note with links to other notes stays a note of format "nexnotes-doc 1" for every reader.

A link to a note is the mark ``link`` with the note's address in the web and the mark ``#nexnotes-note``
(``notedoc/notelinks.py``), nothing the format did not know before. The fixture ``notelink`` (``interop/cases.mjs``)
holds three, at two different servers' addresses, one to a note made in the iPhone app (22 characters of
base64url as its id); the server reads them as links to notes, keeps them through its
cleaning and its Markdown, and the published iPhone app (its own bundle of the format, ``nexnotes-ios``) opens the
note editable and keeps both through an edit (``interop/check-ios.mjs notelink``; skipped where the app's repository
or Node is not next to this one).
"""

from __future__ import annotations

import json
import subprocess

import pytest

from app.notedoc import doc as notedoc
from app.notedoc.markdown import from_markdown, to_markdown
from app.notedoc.notelinks import note_link

from .test_notes30_interop import BUNDLE, FIXTURES, INTEROP, _ready
from .test_notes32_interop import _links

EXPECTED = [("0b8e3c3e-6f39-4c41-9a8e-1f2b3c4d5e6f", None), ("7d1f2a90-3b4c-4d5e-8f60-718293a4b5c6", "ablauf"),
            ("Qm9Wb21pUGhvbmVfMDAwMD", None)]


def test_notes33_ec1_the_server_reads_and_keeps_the_links_to_notes_the_browser_wrote():
    update = (FIXTURES / "notelink.bin").read_bytes()
    expected = json.loads((FIXTURES / "notelink.json").read_text("utf-8"))
    doc = notedoc.load(update)
    assert notedoc.to_json(doc) == expected["doc"]
    cleaned = notedoc.clean_doc(notedoc.to_json(doc))
    assert cleaned == expected["doc"]
    assert [note_link(href) for href in _links(cleaned)] == EXPECTED
    assert [note_link(href) for href in _links(from_markdown(to_markdown(doc)))] == EXPECTED


@pytest.mark.skipif(_ready() is None, reason="Node, the interop packages or the iPhone app's bundle are missing")
def test_notes33_ec1_the_published_iphone_app_edits_the_note_and_keeps_its_links_to_notes():
    node = _ready()
    assert node is not None
    done = subprocess.run([node, "check-ios.mjs", str(BUNDLE), str(FIXTURES / "notelink.bin"), "notelink"], cwd=INTEROP,
                          capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {"readOnly": False, "unknown": [], "notelinks": 3}
