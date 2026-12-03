"""nexnotes and nexcanvas (module verbinden 0.4.0, V66; plan "Entwurf nexcanvas und nexnotes verbinden", rules N1 to N5).

* **nexnotes grants ``notes.read``** (``/api/v1/note-cards``): the contract cases with nexcanvas as the partner (they
  stay silent with the partner the other contract tests play), and what a note for a board names and leaves out.
* **nexnotes uses ``boards.read``** ("Einfügen › Board", ``/api/canvas/…``, ``POST /api/notes/{id}/boards``) against
  a stand-in for nexcanvas behind the module's own way of asking (``reach``), connected the way the module keeps a
  connection after "Verbinden" and the consent.
"""

from __future__ import annotations

import base64
import io
import json
import secrets
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app import notedoc
from app.db import SessionLocal
from app.models import Account, Folder, Note
from app.models_attachments import Attachment
from app.notedoc import boards as doc_boards
from app.notedoc.markdown import to_plain
from app.services import canvas_boards
from app.services.verbinden_store import VerbindenStore
from app.vendor import nexverbinden
from app.vendor.nexverbinden import reach

from .conftest import make_account, new_client
from .test_notes3 import new_note, stored_doc
from .test_notes10 import add_blocks

sys.path.insert(0, str(Path(__file__).parent / "nexverbinden"))

import test_nexverbinden_use as use
import verbinden_contract as contract

from .nexverbinden_adapter import Adapter

# --- nexnotes grants notes.read -------------------------------------------------------------------------------------

PHOTO_ID = "A" * 22


def make_note(owner_id: int, folder_id: str, title: str, blocks: list[dict[str, Any]], *, locked: bool = False) -> str:
    doc = notedoc.new_doc(title, {"type": "doc", "content": blocks})
    with SessionLocal() as db:
        row = Note(owner_id=owner_id, folder_id=folder_id, title=title, ydoc=doc.get_update(), text=to_plain(doc),
                   locked=locked)
        db.add(row)
        db.commit()
        return row.id


def paragraph(text: str) -> dict[str, Any]:
    return {"type": "paragraph", "content": [{"type": "text", "text": text}]}


def checklist(*items: tuple[str, bool]) -> dict[str, Any]:
    return {"type": "taskList", "content": [
        {"type": "taskItem", "attrs": {"checked": checked}, "content": [paragraph(text)]} for text, checked in items]}


BOARD_CARD = {"type": "linkPreview", "attrs": {
    "href": "https://canvas.example.com/b/brd_1#nexnotes-board=1764756000000", "title": "Raumplan",
    "site": "nexcanvas", "description": "Schule", "image": PHOTO_ID}}


class BoardAdapter(Adapter):
    """nexnotes with nexcanvas as the partner, the owner with a note in the inbox and one in the other folder."""

    partner = "nexcanvas"

    def start(self, folder: Path, *, older: bool = False) -> None:
        super().start(folder, older=older)
        with SessionLocal() as db:
            folders = list(db.scalars(select(Folder).where(Folder.owner_id == self.ids["owner"])))
        self.folders = {row.kind: row.id for row in folders}
        inbox = self.folders["inbox"]
        work = next(row.id for row in folders if row.kind != "inbox")
        self.made = {
            "shopping": make_note(self.ids["owner"], inbox, "Einkauf", [
                paragraph("Für Samstag"), checklist(("Milch", True), ("Brot", False)),
                {"type": "image", "attrs": {"id": PHOTO_ID, "name": "secret-photo.jpg"}}, BOARD_CARD]),
            "work": make_note(self.ids["owner"], work, "Projekt", [paragraph("Zweiter Ordner")]),
            "locked": make_note(self.ids["owner"], inbox, "Tresor", [paragraph("geheim")], locked=True),
        }


@pytest.fixture
def board_world(tmp_path: Path) -> Iterator[Any]:
    adapter = BoardAdapter()
    yield from contract.world(contract.package(adapter), adapter, tmp_path)


def test_verbinden_contract_notes_for_a_board_show_only_title_text_checklist_and_folder(board_world):
    use.test_notes_for_a_board_show_only_title_text_checklist_and_folder(board_world)


def test_verbinden_contract_nexcanvas_reads_notes_only_in_the_folders_chosen(board_world):
    use.test_starting_in_the_app_with_the_data_gives_only_the_areas_chosen_in_the_card(board_world)


def _read(world: Any, path: str) -> Any:
    answer = world.partner_calls_app(path)
    assert getattr(answer, "status", None) == 200, answer
    return answer.data


def test_verbinden_a_note_for_a_board_names_text_checklist_and_folder_never_attachments(board_world):
    assert board_world.connect("partner").status_code == 200
    found = {note["id"]: note for note in _read(board_world, "/api/v1/note-cards")["notes"]}
    shopping = found[board_world.app.made["shopping"]]
    assert set(shopping) == {"id", "title", "text", "checklist", "folder", "updated", "open"}
    assert shopping["title"] == "Einkauf"
    assert shopping["checklist"] == [{"text": "Milch", "checked": True}, {"text": "Brot", "checked": False}]
    # The checklist comes once (as checklist), the picture never, the board as one line (N5).
    assert shopping["text"] == "Für Samstag\nBoard: Raumplan"
    assert "secret-photo" not in json.dumps(shopping) and PHOTO_ID not in json.dumps(shopping)
    assert "canvas.example.com" not in json.dumps(shopping)
    assert shopping["folder"] == {"name": "Inbox", "symbol": "inbox", "color": ""}
    assert shopping["open"] == f"/notes/{shopping['id']}"
    # A locked note is the owner's alone.
    assert board_world.app.made["locked"] not in found


def test_verbinden_note_cards_by_words_and_by_id_in_order(board_world):
    assert board_world.connect("partner").status_code == 200
    notes = board_world.app.made
    by_words = _read(board_world, "/api/v1/note-cards?q=samstag")["notes"]
    assert [note["id"] for note in by_words] == [notes["shopping"]]
    # In the order asked, either way round; what the connection does not reach is left out.
    for first, second in (("work", "shopping"), ("shopping", "work")):
        asked = f"/api/v1/note-cards?id={notes[first]}&id=gone-0000&id={notes['locked']}&id={notes[second]}"
        assert [note["id"] for note in _read(board_world, asked)["notes"]] == [notes[first], notes[second]]
    one = _read(board_world, f"/api/v1/note-cards/{notes['work']}")
    assert one["title"] == "Projekt" and one["text"] == "Zweiter Ordner"
    gone = board_world.partner_calls_app(f"/api/v1/note-cards/{notes['locked']}")
    assert getattr(gone, "status", None) == 404


def test_verbinden_notes_read_opens_nothing_else_and_nothing_opens_it_without_it(board_world, client, operator):
    assert board_world.connect("partner").status_code == 200
    # nexcanvas' token reads notes, it adds none (notes.add is nextime's).
    added = board_world.partner_calls_app(("POST", "/api/v1/notes", {"title": "Vom Board"}))
    assert getattr(added, "status", None) == 403, added
    assert added.data["detail"]["code"] == "purpose_missing"
    # An API key opens none of these routes.
    with SessionLocal() as db:
        from app.services import apitokens

        owner = db.get(Account, board_world.app.ids["owner"])
        _row, key = apitokens.make(db, owner, "Script", kind="api", level="read", days=30)
    program = TestClient(client.app)
    refused = program.get("/api/v1/note-cards", headers={"Authorization": f"Bearer {key}"})
    assert refused.status_code == 401, refused.text
    assert program.get("/api/v1/note-cards").status_code == 401


# --- nexnotes uses boards.read ------------------------------------------------------------------------------------

CANVAS = "https://canvas.example.com"
GOOD = "ncv_" + "g" * 40
BOARD = "brd_raumplan"
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500"><rect width="800" height="500" '
       'fill="#fbfbfc"/><text x="20" y="40">Milch</text></svg>')


def _png(color=(242, 193, 78)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (800, 500), color).save(out, "PNG")
    return out.getvalue()


class FakeNexcanvas:
    """nexcanvas' routes for ``boards.read``: boards by words or by id, the picture as JSON; who asked and how."""

    def __init__(self) -> None:
        self.boards = {
            BOARD: {"id": BOARD, "title": "Raumplan", "space": {"name": "Schule", "symbol": "school",
                                                                 "color": "#f2643f"},
                    "updated": "2026-12-03T10:00:00+00:00", "picture": f"/api/v1/board-cards/{BOARD}/picture",
                    "open": f"/b/{BOARD}"},
        }
        self.svg = SVG
        self.requests: list[httpx.Request] = []
        self.down = False

    def resolve(self, host: str, _port: int) -> list[str]:
        if host != "canvas.example.com":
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
        if path == "/api/v1/board-cards":
            if "id" in query:
                return httpx.Response(200, json={"boards": [self.boards[key] for key in query["id"]
                                                            if key in self.boards], "more": False})
            words = query.get("q", [""])[0].casefold()
            found = [board for board in self.boards.values() if words in board["title"].casefold()]
            return httpx.Response(200, json={"boards": found, "more": False})
        if path.startswith("/api/v1/board-cards/") and path.endswith("/picture"):
            if path.split("/")[4] not in self.boards:
                return httpx.Response(404, json={"detail": {"code": "not_found"}})
            return httpx.Response(200, json={"type": "image/svg+xml", "svg": self.svg,
                                             "updated": "2026-12-03T10:00:00+00:00"})
        return httpx.Response(404, json={"detail": {"code": "not_found"}})


def connect_nexcanvas(account_id: int, base: str = CANVAS) -> None:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        store = VerbindenStore(db)
        held = json.dumps({"access": GOOD, "refresh": "ncvr_" + secrets.token_urlsafe(16),
                           "expires": (now + timedelta(hours=1)).isoformat(), "own": "https://notes.example.com"})
        store.save(nexverbinden.Connection(
            id=secrets.token_urlsafe(16), account_id=account_id, partner="nexcanvas", partner_base=base,
            partner_account="Robin", uses=("boards.read",), grants=(), areas_granted=None, areas_used=None,
            held=store.seal(held), issued_access_hash=secrets.token_hex(32), issued_refresh_hash=secrets.token_hex(32),
            issued_access_expires=now + timedelta(hours=1), created_at=now))
        store.commit()


@pytest.fixture
def canvas(monkeypatch) -> Iterator[FakeNexcanvas]:
    stand_in = FakeNexcanvas()
    monkeypatch.setattr(reach, "RESOLVER", stand_in.resolve)
    monkeypatch.setattr(reach, "TRANSPORT", httpx.MockTransport(stand_in.handle))
    canvas_boards.forget()
    yield stand_in
    canvas_boards.forget()


@pytest.fixture
def linked(client: TestClient, operator: Account, canvas: FakeNexcanvas) -> FakeNexcanvas:
    connect_nexcanvas(operator.id)
    return canvas


def put(client: TestClient, note_id: str, picture: bytes | None = None, **extra: Any):
    body = {"board": BOARD, "picture": base64.b64encode(picture).decode() if picture else None, **extra}
    return client.post(f"/api/notes/{note_id}/boards", json=body)


def test_verbinden_board_dialog_without_nexcanvas_hears_not_connected(client, operator, canvas):
    assert client.get("/api/canvas/status").json() == {"connected": False}
    answer = client.get("/api/canvas/boards", params={"q": "raum"})
    assert answer.status_code == 409 and answer.json()["detail"]["code"] == "nexcanvas_not_connected"
    assert canvas.requests == []


def test_verbinden_board_search_finds_the_boards_nexcanvas_gives(client, linked):
    assert client.get("/api/canvas/status").json() == {"connected": True}
    found = client.get("/api/canvas/boards", params={"q": "raum"}).json()
    assert found == {"more": False, "boards": [{
        "id": BOARD, "title": "Raumplan", "space": {"name": "Schule", "symbol": "school", "color": "#f2643f"},
        "updated": "2026-12-03T10:00:00+00:00", "open": f"{CANVAS}/b/{BOARD}"}]}
    # Without words: the ones changed last, as nexcanvas lists them.
    assert len(client.get("/api/canvas/boards").json()["boards"]) == 1
    linked.down = True
    away = client.get("/api/canvas/boards", params={"q": "raum"})
    assert away.status_code == 502 and away.json()["detail"]["code"] == "nexcanvas_unreachable"


def test_verbinden_the_picture_comes_as_svg_for_the_browser_and_only_an_svg(client, linked):
    answer = client.get(f"/api/canvas/boards/{BOARD}/picture")
    assert answer.status_code == 200 and answer.json() == {"svg": SVG}
    asked = linked.requests[-1]
    assert parse_qs(urlsplit(str(asked.url)).query) == {"look": ["light"], "width": ["800"]}
    linked.svg = "<html><script>alert(1)</script></html>"
    assert client.get(f"/api/canvas/boards/{BOARD}/picture").json()["detail"]["code"] == "board_picture_unreadable"
    gone = client.get("/api/canvas/boards/brd_gone/picture")
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "board_gone"


def test_verbinden_the_picture_comes_in_the_look_the_page_asks_for_and_light_for_anything_else(client, linked):
    # Decided 03.12.2026 after the first live test: the picture follows the page's look at that moment.
    looks = []
    for asked in ("dark", "light", "sepia", "DARK", ""):
        answer = client.get(f"/api/canvas/boards/{BOARD}/picture", params={"look": asked})
        assert answer.status_code == 200, answer.text
        looks.append(parse_qs(urlsplit(str(linked.requests[-1].url)).query)["look"])
    assert looks == [["dark"], ["light"], ["light"], ["light"], ["light"]]
    # Without one: light, as before.
    client.get(f"/api/canvas/boards/{BOARD}/picture")
    assert parse_qs(urlsplit(str(linked.requests[-1].url)).query)["look"] == ["light"]


def test_verbinden_a_board_goes_in_as_a_link_card_with_its_picture_as_pixels(client, operator, linked):
    note = new_note(client, title="Unterricht")
    made = put(client, note["id"], _png())
    assert made.status_code == 200, made.text
    card = made.json()
    assert card["title"] == "Raumplan" and card["description"] == "Schule" and card["site"] == "nexcanvas"
    base, board_id, at = doc_boards.board_of(card["href"])
    assert (base, board_id) == (CANVAS, BOARD)
    assert abs(at / 1000 - datetime.now(UTC).timestamp()) < 60
    with SessionLocal() as db:
        picture = db.get(Attachment, card["image"])
        assert picture is not None and picture.note_id == note["id"] and picture.kind == "linkimage"
        assert picture.mime == "image/webp"
    # N1: nothing but questions went to nexcanvas.
    assert {request.method for request in linked.requests} == {"GET"}
    # Without a picture (the browser could not draw it) the card has name and space only.
    bare = put(client, note["id"]).json()
    assert bare["image"] is None and bare["title"] == "Raumplan"
    # Only pixels are kept: what is no picture (an SVG sent back as it came) gives a card without one.
    sneaky = put(client, note["id"], SVG.encode()).json()
    assert sneaky["image"] is None


def test_verbinden_a_board_card_is_a_link_card_of_format_one_and_one_line_of_text(client, operator, linked):
    note = new_note(client, title="Unterricht")
    card = put(client, note["id"], _png()).json()
    add_blocks(note["id"], operator.id, {"type": "linkPreview", "attrs": card})
    stored = notedoc.to_json(stored_doc(note["id"]))
    blocks = [block for block in stored["content"] if block["type"] == "linkPreview"]
    assert blocks and blocks[0]["attrs"]["href"] == card["href"] and blocks[0]["attrs"]["image"] == card["image"]
    assert doc_boards.is_board_card(blocks[0]) and doc_boards.line_of(blocks[0]) == "Board: Raumplan"


def test_verbinden_auffrischen_takes_a_new_picture_over_the_own_connection(client, operator, linked):
    note = new_note(client, title="Unterricht")
    first = put(client, note["id"], _png()).json()
    again = put(client, note["id"], _png((90, 122, 82)), href=first["href"])
    assert again.status_code == 200, again.text
    assert again.json()["image"] != first["image"]
    # N2: gone in nexcanvas, the card is told so (and keeps what it showed: nothing changes in the note).
    del linked.boards[BOARD]
    gone = put(client, note["id"], _png(), href=first["href"])
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "board_gone"
    # F1: a board of another nexcanvas than the one connected is not read over this connection.
    elsewhere = first["href"].replace(CANVAS, "https://other-canvas.example.com")
    refused = put(client, note["id"], _png(), href=elsewhere)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "board_elsewhere"
    # The board named in the body is the one of the card.
    mixed = client.post(f"/api/notes/{note['id']}/boards", json={"board": "brd_other", "href": first["href"]})
    assert mixed.status_code == 422


def test_verbinden_a_locked_note_or_a_read_right_takes_no_board(client, operator, linked):
    from .test_notes13 import share

    note = new_note(client, title="Tresor")
    with SessionLocal() as db:
        row = db.get(Note, note["id"])
        row.locked = True
        db.commit()
    locked = put(client, note["id"], _png())
    assert locked.status_code in (404, 409)
    assert not any(request.url.path.startswith("/api/v1/board-cards") for request in linked.requests)
    reader = make_account("lena")
    open_note = new_note(client, title="Geteilt")
    share(client, "note", open_note["id"], reader, "read")
    as_reader = new_client(reader)
    connect_nexcanvas(reader.id)
    assert put(as_reader, open_note["id"], _png()).status_code in (403, 404)
