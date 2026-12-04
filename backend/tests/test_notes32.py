"""NOTES-32 Sprungmarken, the server's part: the anchors of headings (AC-2, the cases shared with the browser and the
iPhone app), jump links ``#<anchor>`` kept by every way into a note while other targets without a scheme stay plain
text (EC-1), Markdown both ways (AC-10), the page of a link for guests (AC-8) and the PDF (AC-9). The editor's part is
tested in the page (``frontend/src/editor/jumps.test.tsx``)."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pypdf
import pytest
from fastapi.testclient import TestClient

from app import notedoc
from app.main import app
from app.notedoc.anchors import heading_anchor, heading_anchors, jump_anchor, jump_href
from app.services import share_page

from .test_notes3 import new_note
from .test_notes13_link import DE, fresh_brake_and_clock, make_link  # noqa: F401
from .test_notes20 import key_for, markdown_of, ok

CASES = json.loads((Path(__file__).resolve().parents[2] / "interop" / "anchor-cases.json").read_text("utf-8"))["cases"]


@pytest.fixture
def visitor() -> TestClient:
    """Somebody without an account, in a browser of its own."""
    with TestClient(app, base_url="http://testserver") as browser:
        yield browser


def D(*blocks: dict) -> dict:
    return {"type": "doc", "content": list(blocks)}


def H(text: str, level: int = 2) -> dict:
    return {"type": "heading", "attrs": {"level": level, "collapsed": False},
            "content": [{"type": "text", "text": text}] if text else []}


def P(*runs: dict) -> dict:
    return {"type": "paragraph", "content": list(runs)}


def T(text: str, href: str | None = None) -> dict:
    run: dict = {"type": "text", "text": text}
    if href is not None:
        run["marks"] = [{"type": "link", "attrs": {"href": href}}]
    return run


def hrefs(document: dict) -> list[str]:
    """The link targets of a document in text order."""
    out: list[str] = []
    for node in document.get("content") or []:
        out += [mark["attrs"]["href"] for mark in node.get("marks") or [] if mark["type"] == "link"]
        out += hrefs(node)
    return out


# --- AC-2: anchors -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES, ids=[" | ".join(case["headings"]) for case in CASES])
def test_notes32_ac2_anchors_are_made_like_github_and_counted_in_text_order(case):
    document = D(*(H(text) for text in case["headings"]))
    found = {id(node): anchor for node, anchor in heading_anchors(document)}
    assert [found.get(id(node)) for node in document["content"]] == case["anchors"]


def test_notes32_ac2_headings_inside_lists_and_quotes_count_too():
    inner = H("Ziel")
    document = D(H("Ziel"), {"type": "blockquote", "content": [inner]})
    assert [anchor for _node, anchor in heading_anchors(document)] == ["ziel", "ziel-1"]
    assert heading_anchor("  Hallo Welt! ") == "hallo-welt"


# --- EC-1: what a jump link is -----------------------------------------------------------------------------------


@pytest.mark.parametrize("href", ["#ziel", "#einführung", " #ziel-1 ", "#日本語", "#a_b"])
def test_notes32_ec1_jump_links_stay_links(href):
    assert jump_href(href) == href.strip()
    doc = notedoc.new_doc("", D(P(T("hin", href))))
    assert hrefs(notedoc.to_json(doc)) == [href.strip()]


@pytest.mark.parametrize("href", ["#", "# ziel", "#zi el", "#a#b", "##", "#\u200bziel", "#z\u00a0iel", "ziel",
                                  "/ziel", "?x=1", "#" + "x" * 201])
def test_notes32_ec1_other_targets_without_a_scheme_are_no_links(href):
    assert jump_href(href) is None and jump_anchor(href) is None
    doc = notedoc.new_doc("", D(P(T("hin", href))))
    assert notedoc.to_json(doc) == D(P(T("hin")))


def test_notes32_ec1_a_link_card_never_takes_a_jump_target():
    card = {"type": "linkPreview", "attrs": {"href": "#ziel", "title": "Ziel"}}
    doc = notedoc.new_doc("", D(card, P(T("x"))))
    assert notedoc.to_json(doc) == D(P(T("x")))


# --- AC-10: Markdown both ways -------------------------------------------------------------------------------------


def test_notes32_ac10_markdown_writes_and_reads_a_jump_link():
    doc = notedoc.new_doc("", D(P(T("Siehe "), T("Einführung", "#einführung")), H("Einführung")))
    text = notedoc.to_markdown(doc)
    assert "[Einführung](#einführung)" in text
    back = notedoc.from_markdown(text)
    assert hrefs(back) == ["#einführung"]


def test_notes32_ac10_a_note_made_from_markdown_and_read_over_mcp_keeps_its_jump_links(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Handbuch", markdown="[Zum Ende](#ende)\n\n## Ende\n\nSchluss")
    assert "[Zum Ende](#ende)" in markdown_of(note["id"])
    read = ok(client, token, "read_note", note_id=note["id"])
    assert "[Zum Ende](#ende)" in json.dumps(read, ensure_ascii=False)
    ok(client, token, "replace_note", note_id=note["id"], etag=read["etag"],
       text="[Nach oben](#anfang)\n\n## Anfang")
    assert "[Nach oben](#anfang)" in markdown_of(note["id"])


# --- AC-8: the page of a link for guests ---------------------------------------------------------------------------


def test_notes32_ac8_the_guest_page_jumps_without_script_and_a_lost_target_is_text(client, operator, visitor):
    note = new_note(client, title="Handbuch",
                    markdown="[Zum Ziel](#ziel) und [ins Leere](#nirgends)\n\n## Ziel\n\n## Ziel\n\nText")
    page = visitor.get(make_link(client, note["id"])["path"], headers=DE)
    assert page.status_code == 200
    text = page.text
    assert '<a class="jump" href="#h-ziel">Zum Ziel</a>' in text
    assert re.search(r'<h3 id="h-ziel">Ziel</h3>', text) and re.search(r'<h3 id="h-ziel-1">Ziel</h3>', text)
    # Without its heading only the text; never a new tab for a jump.
    assert "ins Leere" in text and 'href="#nirgends"' not in text and "#h-nirgends" not in text
    jump = re.search(r'<a class="jump"[^>]*>', text).group(0)
    assert "target" not in jump
    assert "<script" not in text.lower()


def test_notes32_ac8_anchors_on_the_page_are_escaped():
    writer = share_page.Writer({}, lambda _id, _kind: None)
    document = D(H('Zitat "x" <b>'), P(T("hin", "#zitat-x-b")))
    writer.know_anchors(document)
    out = writer.blocks(document["content"])
    assert '<h3 id="h-zitat-x-b">Zitat &quot;x&quot; &lt;b&gt;</h3>' in out
    assert '<a class="jump" href="#h-zitat-x-b">hin</a>' in out


# --- AC-9: the PDF ------------------------------------------------------------------------------------------------


def _internal_links(content: bytes) -> int:
    reader = pypdf.PdfReader(io.BytesIO(content))
    count = 0
    for page in reader.pages:
        for annot in page.get("/Annots") or []:
            found = annot.get_object()
            action = found.get("/A")
            if found.get("/Dest") is not None or (action is not None and action.get_object().get("/S") == "/GoTo"):
                count += 1
    return count


def test_notes32_ac9_the_pdf_jumps_inside_itself_and_a_lost_target_is_only_text(client, operator, visitor):
    note = new_note(client, title="Handbuch",
                    markdown="[Zum Ziel](#ziel) und [ins Leere](#nirgends)\n\n## Ziel\n\nText")
    link = make_link(client, note["id"])
    pdf = visitor.get(f"{link['path']}/pdf", headers=DE)
    assert pdf.status_code == 200, pdf.text
    assert _internal_links(pdf.content) == 1
    words = "".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(pdf.content)).pages)
    assert "Zum Ziel" in words and "ins Leere" in words
