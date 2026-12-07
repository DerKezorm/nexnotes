"""nexnotes and nexdesign (module verbinden 0.5.0, V67, DESIGN-23 "Designs in nexnotes und nexlore"): nexnotes uses
``designs.read`` ("Einfügen › Design", ``/api/nexdesign/…``, ``POST /api/notes/{id}/designs``) against a stand-in
for nexdesign behind the module's own way of asking (``reach``), connected the way the module keeps a connection after
"Verbinden" and the consent. nexdesign uses nothing here.
"""

from __future__ import annotations

import base64
import io
import json
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import notedoc
from app.db import SessionLocal
from app.models import Account
from app.models_attachments import Attachment
from app.notedoc import designs as doc_designs
from app.services import nexdesign_designs
from app.services.verbinden_store import VerbindenStore
from app.vendor import nexverbinden
from app.vendor.nexverbinden import reach

from .test_notes3 import new_note, stored_doc
from .test_notes10 import add_blocks

DESIGNS = "https://design.example.com"
GOOD = "dsv_" + "g" * 40
DESIGN = "d_flyer"


def _jpeg(color=(132, 204, 22), size=(800, 1131)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG")
    return out.getvalue()


class FakeNexdesign:
    """nexdesign's routes for ``designs.read``: designs by words or by id, the picture as JSON; who asked and how."""

    def __init__(self) -> None:
        self.designs = {
            DESIGN: {"id": DESIGN, "name": "Sommerfest <script>alert(1)</script>",
                     "updated": "2026-12-07T10:00:00+00:00", "picture": f"/api/v1/design-cards/{DESIGN}/picture",
                     "open": f"/design/{DESIGN}"},
        }
        self.color = (132, 204, 22)
        self.requests: list[httpx.Request] = []
        self.down = False
        self.more = False

    def resolve(self, host: str, _port: int) -> list[str]:
        if host != "design.example.com":
            raise reach.outbound.Unreachable(host)
        return ["93.184.216.36"]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        if request.headers.get("authorization") != f"Bearer {GOOD}":
            return httpx.Response(401, json={"detail": {"code": "token_invalid"}})
        path = request.url.path
        query = parse_qs(urlsplit(str(request.url)).query)
        if path == "/api/v1/design-cards":
            if "id" in query:
                return httpx.Response(200, json={"designs": [self.designs[key] for key in query["id"]
                                                             if key in self.designs], "more": False})
            words = query.get("q", [""])[0].casefold()
            found = [one for one in self.designs.values() if words in one["name"].casefold()]
            return httpx.Response(200, json={"designs": found, "more": self.more})
        if path.startswith("/api/v1/design-cards/") and path.endswith("/picture"):
            if path.split("/")[4] not in self.designs:
                return httpx.Response(404, json={"detail": {"code": "not_found"}})
            return httpx.Response(200, json={"type": "image/jpeg", "data": base64.b64encode(_jpeg(self.color)).decode(),
                                             "name": "Sommerfest", "updated": "2026-12-07T10:00:00+00:00",
                                             "pages": 3})
        return httpx.Response(404, json={"detail": {"code": "not_found"}})


def connect_nexdesign(account_id: int, base: str = DESIGNS) -> None:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        store = VerbindenStore(db)
        held = json.dumps({"access": GOOD, "refresh": "dsvr_" + secrets.token_urlsafe(16),
                           "expires": (now + timedelta(hours=1)).isoformat(), "own": "https://notes.example.com"})
        store.save(nexverbinden.Connection(
            id=secrets.token_urlsafe(16), account_id=account_id, partner="nexdesign", partner_base=base,
            partner_account="Robin", uses=("designs.read",), grants=(), areas_granted=None, areas_used=None,
            held=store.seal(held), issued_access_hash=secrets.token_hex(32), issued_refresh_hash=secrets.token_hex(32),
            issued_access_expires=now + timedelta(hours=1), created_at=now))
        store.commit()


@pytest.fixture
def design(monkeypatch) -> Iterator[FakeNexdesign]:
    stand_in = FakeNexdesign()
    monkeypatch.setattr(reach, "RESOLVER", stand_in.resolve)
    monkeypatch.setattr(reach, "TRANSPORT", httpx.MockTransport(stand_in.handle))
    nexdesign_designs.forget()
    yield stand_in
    nexdesign_designs.forget()


@pytest.fixture
def linked(client: TestClient, operator: Account, design: FakeNexdesign) -> FakeNexdesign:
    connect_nexdesign(operator.id)
    return design


def put(client: TestClient, note_id: str, **extra: object):
    return client.post(f"/api/notes/{note_id}/designs", json={"design": DESIGN, **extra})


def test_design_dialog_without_nexdesign_hears_not_connected(client, operator, design):
    assert client.get("/api/nexdesign/status").json() == {"connected": False}
    answer = client.get("/api/nexdesign/designs", params={"q": "sommer"})
    assert answer.status_code == 409 and answer.json()["detail"]["code"] == "nexdesign_not_connected"
    assert design.requests == []


def test_design_search_finds_what_nexdesign_gives_and_says_when_there_are_more(client, linked):
    assert client.get("/api/nexdesign/status").json() == {"connected": True}
    found = client.get("/api/nexdesign/designs", params={"q": "sommer"}).json()
    assert found == {"more": False, "designs": [{
        "id": DESIGN, "name": "Sommerfest <script>alert(1)</script>", "updated": "2026-12-07T10:00:00+00:00",
        "open": f"{DESIGNS}/design/{DESIGN}"}]}
    assert parse_qs(urlsplit(str(linked.requests[-1].url)).query) == {"q": ["sommer"], "limit": ["20"]}
    linked.more = True
    assert client.get("/api/nexdesign/designs").json()["more"] is True
    linked.down = True
    away = client.get("/api/nexdesign/designs", params={"q": "sommer"})
    assert away.status_code == 502 and away.json()["detail"]["code"] == "nexdesign_unreachable"


def test_design_thumb_is_drawn_anew_and_small(client, linked):
    answer = client.get(f"/api/nexdesign/designs/{DESIGN}/thumb")
    assert answer.status_code == 200 and answer.headers["content-type"] == "image/webp"
    assert parse_qs(urlsplit(str(linked.requests[-1].url)).query) == {"width": ["240"]}
    gone = client.get("/api/nexdesign/designs/d_gone/thumb")
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "design_gone"


def test_a_design_goes_in_as_a_link_card_with_the_picture_of_its_first_page(client, operator, linked):
    note = new_note(client, title="Fest")
    made = put(client, note["id"])
    assert made.status_code == 200, made.text
    card = made.json()
    assert card["title"] == "Sommerfest <script>alert(1)</script>" and card["site"] == "nexdesign"
    base, design_id, at = doc_designs.design_of(card["href"])
    assert (base, design_id) == (DESIGNS, DESIGN)
    assert abs(at / 1000 - datetime.now(UTC).timestamp()) < 60
    with SessionLocal() as db:
        picture = db.get(Attachment, card["image"])
        assert picture is not None and picture.note_id == note["id"] and picture.kind == "linkimage"
        assert picture.mime == "image/webp"
    assert parse_qs(urlsplit(str(linked.requests[-1].url)).query) == {"width": ["800"]}
    # Nothing but questions went to nexdesign.
    assert {request.method for request in linked.requests} == {"GET"}
    add_blocks(note["id"], operator.id, {"type": "linkPreview", "attrs": card})
    stored = notedoc.to_json(stored_doc(note["id"]))
    blocks = [block for block in stored["content"] if block["type"] == "linkPreview"]
    assert blocks and doc_designs.is_design_card(blocks[0]) and blocks[0]["attrs"]["image"] == card["image"]


def test_auffrischen_takes_a_new_picture_and_says_why_when_it_cannot(client, operator, linked):
    note = new_note(client, title="Fest")
    first = put(client, note["id"]).json()
    linked.color = (30, 30, 30)
    again = put(client, note["id"], href=first["href"])
    assert again.status_code == 200, again.text
    assert again.json()["image"] != first["image"]
    # EC-1: gone in nexdesign (trash, no longer shared): the card is told so and keeps what it showed.
    del linked.designs[DESIGN]
    gone = put(client, note["id"], href=first["href"])
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "design_gone"
    # EC-2: nexdesign away.
    linked.down = True
    away = put(client, note["id"], href=first["href"])
    assert away.status_code == 502 and away.json()["detail"]["code"] == "nexdesign_unreachable"
    linked.down = False
    # A design of another nexdesign than the one connected is not read over this connection.
    elsewhere = first["href"].replace(DESIGNS, "https://other-design.example.com")
    refused = put(client, note["id"], href=elsewhere)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "design_elsewhere"
    mixed = client.post(f"/api/notes/{note['id']}/designs", json={"design": "d_other", "href": first["href"]})
    assert mixed.status_code == 422
