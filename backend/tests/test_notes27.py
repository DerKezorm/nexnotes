"""NOTES-27 Kopierknopf an Codeblöcken, the server's part: the page of a link for guests (``/l/<token>``) carries the
button on every whole code block and the one script that makes it work, by its nonce; a note without a code block
keeps its page without any script; the PDF never shows the button. The editor's button is tested in the page
(``frontend/src/editor/codeCopy.test.tsx``)."""

from __future__ import annotations

import html
import io
import re

import pypdf
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import share_page

from .test_notes3 import new_note
from .test_notes13_link import DE, fresh_brake_and_clock, make_link  # noqa: F401


@pytest.fixture
def visitor() -> TestClient:
    """Somebody without an account, in a browser of its own."""
    with TestClient(app, base_url="http://testserver") as browser:
        yield browser


CODE = 'ssh relay && docker compose up -d\n  cat "<a & b>"'


def code_note(client, markdown: str = "Befehle:\n\n```\n" + CODE + "\n```\n\nEnde") -> dict:
    return new_note(client, title="Server", markdown=markdown)


def test_notes27_ac6_the_page_for_guests_has_a_named_button_on_every_code_block(client, operator, visitor):
    note = code_note(client, "```\nerster\n```\n\nText\n\n```\n" + CODE + "\n```")
    link = make_link(client, note["id"])
    page = visitor.get(link["path"], headers=DE)
    assert page.status_code == 200
    text = page.text
    buttons = re.findall(r"<button[^>]*class=\"copy\"[^>]*>", text)
    assert len(buttons) == 2
    assert all('aria-label="Code kopieren"' in button and " hidden " in button for button in buttons)
    assert 'data-done="Code kopiert"' in buttons[0]
    # The text of the block, escaped, exactly as it stands: what the button copies (``textContent``).
    blocks = re.findall(r'<div class="code"><pre><code>(.*?)</code></pre>', text, re.DOTALL)
    assert [html.unescape(block) for block in blocks] == ["erster", CODE]
    # In English for an English browser.
    english = visitor.get(link["path"], headers={"Accept-Language": "en"}).text
    assert 'aria-label="Copy code"' in english


def test_notes27_ac6_the_one_script_runs_by_its_nonce_and_nothing_else_may(client, operator, visitor):
    link = make_link(client, code_note(client)["id"])
    page = visitor.get(link["path"])
    policy = page.headers["content-security-policy"]
    nonce = re.search(r"script-src 'nonce-([A-Za-z0-9_-]+)'", policy).group(1)
    scripts = re.findall(r"<script([^>]*)>", page.text)
    assert scripts == [f' nonce="{nonce}"']
    assert "default-src 'none'" in policy and "'unsafe-inline'" not in policy and "'unsafe-eval'" not in policy
    assert "connect-src" not in policy and "http" not in policy
    # The script copies and shows, nothing more: no request, no storage, no other page.
    script = re.search(r"<script[^>]*>(.*?)</script>", page.text, re.DOTALL).group(1)
    for never in ("fetch", "XMLHttpRequest", "localStorage", "cookie", "location", "eval", "innerHTML", "import"):
        assert never not in script, never


def test_notes27_ac6_a_note_without_a_code_block_keeps_its_page_without_any_script(client, operator, visitor):
    note = new_note(client, title="Einkauf", markdown="Milch und `code im Satz`")
    page = visitor.get(make_link(client, note["id"])["path"])
    assert "<script" not in page.text.lower() and "script-src" not in page.headers["content-security-policy"]
    # AC-5: code in a sentence has no button.
    assert 'class="copy"' not in page.text and "<code>code im Satz</code>" in page.text


def test_notes27_ac7_the_pdf_has_no_button(client, operator, visitor):
    note = code_note(client)
    link = make_link(client, note["id"])
    pdf = visitor.get(f"{link['path']}/pdf", headers=DE)
    assert pdf.status_code == 200
    words = "".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(pdf.content)).pages)
    assert "ssh relay" in words
    assert "kopieren" not in words.lower() and "copy" not in words.lower()
    # Printing the page hides the button as well.
    assert ".code .copy{display:none}" in share_page._STYLE.split("@media print")[1]


def test_notes27_ac3_without_hover_the_button_shows_at_once_on_the_page_too():
    assert "@media (hover:none){.code .copy{opacity:1}}" in share_page._STYLE
    assert ".code:hover .copy" in share_page._STYLE


def test_notes27_has_code_finds_a_block_at_any_depth():
    nested = {"type": "doc", "content": [{"type": "blockquote", "content": [{"type": "codeBlock", "content": []}]}]}
    assert share_page.has_code(nested) is True
    assert share_page.has_code({"type": "doc", "content": [{"type": "paragraph"}]}) is False
