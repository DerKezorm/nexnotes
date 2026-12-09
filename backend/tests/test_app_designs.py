"""Designs from nexdesign in the iPhone and iPad app (NOTESIOS-34): a paired device uses the browser's routes with its
own token, as for nexlore and nextasks (``/api/nexdesign/…``, ``POST /api/notes/{id}/designs``), and the card's picture
comes as any attachment (``/api/attachments/{id}/file``). ``hello`` names the feature ``designs``, so the app offers
"Design" only on a server that has them."""

from __future__ import annotations

import pytest

from app import notedoc
from app.notedoc import designs as doc_designs

from .conftest import make_account, new_client
from .test_notes3 import new_note, stored_doc
from .test_notes10 import add_blocks
from .test_notes24 import paired
from .test_verbinden_nexdesign import DESIGN, connect_nexdesign, design  # noqa: F401


def test_notesios34_hello_names_designs(client, operator):
    assert "designs" in paired(client).get("/hello").json()["features"]


@pytest.mark.usefixtures("design")
def test_notesios34_a_device_finds_puts_and_refreshes_a_design_with_its_own_token(client, operator):
    device = paired(client)
    headers = device.headers
    # Not connected yet: the app hears it and offers nothing.
    assert client.get("/api/nexdesign/status", headers=headers).json() == {"connected": False}
    connect_nexdesign(operator.id)
    assert client.get("/api/nexdesign/status", headers=headers).json() == {"connected": True}
    found = client.get("/api/nexdesign/designs", params={"q": "sommer"}, headers=headers)
    assert found.status_code == 200, found.text
    assert [row["id"] for row in found.json()["designs"]] == [DESIGN]
    thumb = client.get(f"/api/nexdesign/designs/{DESIGN}/thumb", headers=headers)
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/webp"

    note = new_note(client, title="Fest")
    made = client.post(f"/api/notes/{note['id']}/designs", json={"design": DESIGN, "href": None}, headers=headers)
    assert made.status_code == 200, made.text
    card = made.json()
    assert doc_designs.design_of(card["href"])[1] == DESIGN
    # The picture comes to the app as every attachment does.
    picture = client.get(f"/api/attachments/{card['image']}/file", headers=headers)
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/webp"
    add_blocks(note["id"], operator.id, {"type": "linkPreview", "attrs": card})
    stored = notedoc.to_json(stored_doc(note["id"]))
    assert any(doc_designs.is_design_card(block) for block in stored["content"] if block["type"] == "linkPreview")

    again = client.post(
        f"/api/notes/{note['id']}/designs", json={"design": DESIGN, "href": card["href"]}, headers=headers
    )
    assert again.status_code == 200, again.text
    assert again.json()["image"] != card["image"]


@pytest.mark.usefixtures("design")
def test_notesios34_a_device_of_someone_else_reaches_no_note_and_no_token_reaches_nothing(client, operator):
    connect_nexdesign(operator.id)
    note = new_note(client, title="Fest")
    lena = make_account("lena")
    with new_client(lena) as theirs:
        hers = paired(theirs)
        refused = theirs.post(
            f"/api/notes/{note['id']}/designs", json={"design": DESIGN, "href": None}, headers=hers.headers
        )
        assert refused.status_code == 404
    with new_client() as nobody:
        assert nobody.get("/api/nexdesign/status").status_code == 401
        assert nobody.get("/api/nexdesign/status", headers={"Authorization": "Bearer nnd_nonsense"}).status_code == 401
