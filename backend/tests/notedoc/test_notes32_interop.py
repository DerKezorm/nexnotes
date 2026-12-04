"""NOTES-32 EC-1: a note with jump links stays a note of format "nexnotes-doc 1" for every reader.

A jump link is the mark ``link`` with ``href`` ``#<anchor>`` (``notedoc/anchors.py``), nothing the format did not know
before. The fixture ``jump`` (``interop/cases.mjs``) holds two; the browser and the server read it like every other
case (``test_notes12_interop``). Here: the server keeps both through its cleaning and its Markdown and finds the
headings they lead to, and the published iPhone app (its own bundle of the format, ``nexnotes-ios``) opens the note
editable and keeps both links through an edit (``interop/check-ios.mjs jump``; skipped where the app's repository or
Node is not next to this one).
"""

from __future__ import annotations

import json
import subprocess

import pytest

from app.notedoc import doc as notedoc
from app.notedoc.anchors import heading_anchors, jump_anchor
from app.notedoc.markdown import from_markdown, to_markdown

from .test_notes30_interop import BUNDLE, FIXTURES, INTEROP, _ready


def _links(document: dict) -> list[str]:
    out: list[str] = []
    for node in document.get("content") or []:
        out += [mark["attrs"]["href"] for mark in node.get("marks") or [] if mark["type"] == "link"]
        out += _links(node)
    return out


def test_notes32_ec1_the_server_reads_and_keeps_the_jump_links_the_browser_wrote():
    update = (FIXTURES / "jump.bin").read_bytes()
    expected = json.loads((FIXTURES / "jump.json").read_text("utf-8"))
    doc = notedoc.load(update)
    assert notedoc.to_json(doc) == expected["doc"]
    cleaned = notedoc.clean_doc(notedoc.to_json(doc))
    assert cleaned == expected["doc"]
    assert _links(cleaned) == ["#ziel", "#zweites-kapitel"]
    # Every link finds its heading.
    anchors = [anchor for _node, anchor in heading_anchors(cleaned)]
    assert [jump_anchor(href) for href in _links(cleaned)] == anchors
    # Markdown there and back keeps them.
    assert _links(from_markdown(to_markdown(doc))) == ["#ziel", "#zweites-kapitel"]


@pytest.mark.skipif(_ready() is None, reason="Node, the interop packages or the iPhone app's bundle are missing")
def test_notes32_ec1_the_published_iphone_app_edits_the_note_and_keeps_its_jump_links():
    node = _ready()
    assert node is not None
    done = subprocess.run([node, "check-ios.mjs", str(BUNDLE), str(FIXTURES / "jump.bin"), "jump"], cwd=INTEROP,
                          capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {"readOnly": False, "unknown": [], "jumps": 2}
