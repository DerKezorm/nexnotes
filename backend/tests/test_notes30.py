"""NOTES-30 Kontakte aus nexfolk: the search of the dialog, putting a contact into a note as a name or a card, reading
it back current from nexfolk for everyone who sees the note, the fallback, the guests of a link, the exports.

nexfolk is a stand-in (``FakeNexfolk``) behind the module verbinden's own way of asking (``reach``), connected the way
the module keeps a connection after "Verbinden" and the consent (purpose ``cards.read``, verbinden 0.3.0)."""

from __future__ import annotations

import base64
import io
import json
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import notedoc
from app.db import SessionLocal
from app.models import Account
from app.models_contacts import NoteContact, NoteContactNote
from app.notedoc import contacts as doc_contacts
from app.services import contacts
from app.services.verbinden_store import VerbindenStore
from app.vendor import nexverbinden
from app.vendor.nexverbinden import reach

from .conftest import make_account, new_client
from .test_notes3 import new_note, stored_doc
from .test_notes10 import add_blocks
from .test_notes13 import share, unshare
from .test_notes13_link import make_link
from .test_notes20 import ok

FOLK = "https://folk.example.com"
GOOD = "nfv_" + "g" * 40
CLEO = "c0ffee00-0000-4000-8000-000000000001"
BEA = "c0ffee00-0000-4000-8000-000000000002"


def _jpeg(color=(138, 79, 125)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (256, 256), color).save(out, "JPEG")
    return out.getvalue()


class FakeNexfolk:
    """nexfolk's routes for ``cards.read``: cards by words or by id, photos; who asked and how often."""

    def __init__(self) -> None:
        self.cards = {
            CLEO: {"id": CLEO, "name": "Cleo Example", "company": "Example Ltd",
                   "phones": [{"kind": "mobile", "value": "+49 30 1234567"}],
                   "emails": [{"kind": "work", "value": "cleo@example.com"}], "photo": "tag-1", "open": f"/?k={CLEO}"},
            BEA: {"id": BEA, "name": "Bea Beispiel", "company": "", "phones": [], "emails": [], "photo": None,
                  "open": f"/?k={BEA}"},
        }
        self.photos = {CLEO: _jpeg()}
        self.requests: list[httpx.Request] = []
        self.down = False

    def resolve(self, host: str, _port: int) -> list[str]:
        if host != "folk.example.com":
            raise reach.outbound.Unreachable(host)
        return ["93.184.216.35"]

    def asked(self, path: str) -> int:
        return sum(1 for request in self.requests if request.url.path == path)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        if request.headers.get("authorization") != f"Bearer {GOOD}":
            return httpx.Response(401, json={"detail": {"code": "token_invalid"}})
        path = request.url.path
        query = parse_qs(urlsplit(str(request.url)).query)
        if path == "/api/v1/cards":
            if "id" in query:
                return httpx.Response(200, json={"cards": [self.cards[key] for key in query["id"] if key in self.cards],
                                                 "more": False})
            words = query.get("q", [""])[0].casefold()
            found = [card for card in self.cards.values() if words and words in json.dumps(card).casefold()]
            return httpx.Response(200, json={"cards": found, "more": False})
        if path.startswith("/api/v1/cards/") and path.endswith("/photo"):
            contact_id = path.split("/")[4]
            if contact_id not in self.photos:
                return httpx.Response(404, json={"detail": {"code": "photo_not_found"}})
            return httpx.Response(200, json={"type": "image/jpeg", "tag": "tag-1",
                                             "data": base64.b64encode(self.photos[contact_id]).decode()})
        return httpx.Response(404, json={"detail": {"code": "not_found"}})


def connect_nexfolk(account_id: int) -> None:
    """A connection with nexfolk as the module keeps it after "Verbinden" and the consent."""
    now = datetime.now(UTC)
    with SessionLocal() as db:
        store = VerbindenStore(db)
        held = json.dumps({"access": GOOD, "refresh": "nfvr_" + secrets.token_urlsafe(16),
                           "expires": (now + timedelta(hours=1)).isoformat(), "own": "https://notes.example.com"})
        store.save(nexverbinden.Connection(
            id=secrets.token_urlsafe(16), account_id=account_id, partner="nexfolk", partner_base=FOLK,
            partner_account="Robin", uses=("cards.read",), grants=(), areas_granted=None, areas_used=None,
            held=store.seal(held), issued_access_hash=secrets.token_hex(32), issued_refresh_hash=secrets.token_hex(32),
            issued_access_expires=now + timedelta(hours=1), created_at=now))
        store.commit()


@pytest.fixture
def folk(monkeypatch) -> FakeNexfolk:
    stand_in = FakeNexfolk()
    monkeypatch.setattr(reach, "RESOLVER", stand_in.resolve)
    monkeypatch.setattr(reach, "TRANSPORT", httpx.MockTransport(stand_in.handle))
    contacts.forget()
    contacts._searches.clear()
    yield stand_in
    contacts.forget()


@pytest.fixture
def linked(client: TestClient, operator: Account, folk: FakeNexfolk) -> FakeNexfolk:
    connect_nexfolk(operator.id)
    return folk


def insert(client: TestClient, note_id: str, contact: str = CLEO, card: bool = False):
    return client.post(f"/api/notes/{note_id}/contacts", json={"contact": contact, "card": card})


def as_name(note_id: str, account_id: int, name: str, href: str) -> None:
    add_blocks(note_id, account_id, {"type": "paragraph", "content": [
        {"type": "text", "text": "Ruf "}, {"type": "text", "text": name, "marks": [{"type": "link", "attrs": {"href": href}}]},
        {"type": "text", "text": " an."}]})


def as_card(note_id: str, account_id: int, name: str, href: str, image: str | None) -> None:
    add_blocks(note_id, account_id, {"type": "linkPreview", "attrs": {
        "href": href, "title": name, "site": doc_contacts.SITE, "image": image}})


def resolve(client: TestClient, note_id: str, *refs: str) -> dict:
    answer = client.get(f"/api/notes/{note_id}/contacts", params=[("ref", ref) for ref in refs])
    assert answer.status_code == 200, answer.text
    return {found["ref"]: found for found in answer.json()["contacts"]}


def put_in(client: TestClient, operator: Account, card: bool = False) -> tuple[dict, dict]:
    note = new_note(client, title="Anrufe")
    made = insert(client, note["id"], card=card)
    assert made.status_code == 201, made.text
    done = made.json()
    if card:
        as_card(note["id"], operator.id, done["name"], done["href"], done["image"])
    else:
        as_name(note["id"], operator.id, done["name"], done["href"])
    return note, done


# --- AC-9, AC-1: the dialog -------------------------------------------------------------------------------------------


def test_notes30_ac9_without_nexfolk_the_dialog_hears_not_connected(client, operator, folk):
    assert client.get("/api/contacts/status").json() == {"connected": False}
    refused = client.get("/api/contacts/search", params={"q": "cleo"})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "nexfolk_not_connected"
    note = new_note(client, title="Anrufe")
    assert insert(client, note["id"]).json()["detail"]["code"] == "nexfolk_not_connected"
    assert folk.requests == []


def test_notes30_ac1_the_search_finds_contacts_in_the_own_nexfolk(client, linked):
    assert client.get("/api/contacts/status").json() == {"connected": True}
    found = client.get("/api/contacts/search", params={"q": "example ltd"}).json()
    assert [card["name"] for card in found["cards"]] == ["Cleo Example"]
    card = found["cards"][0]
    assert card["id"] == CLEO and card["company"] == "Example Ltd" and card["photo"] is True
    assert card["phones"][0]["value"] == "+49 30 1234567" and card["emails"][0]["value"] == "cleo@example.com"
    assert client.get("/api/contacts/search", params={"q": "nobody"}).json() == {"cards": [], "more": False}
    assert client.get("/api/contacts/search", params={"q": "  "}).json() == {"cards": [], "more": False}
    # Over the connection: nexfolk's token for it, its own route for cards.
    assert all(request.headers["authorization"] == f"Bearer {GOOD}" for request in linked.requests)
    assert linked.asked("/api/v1/cards") == 2


def test_notes30_ec7_a_search_while_nexfolk_is_away_says_so(client, linked):
    linked.down = True
    answer = client.get("/api/contacts/search", params={"q": "cleo"})
    assert answer.status_code == 502 and answer.json()["detail"]["code"] == "nexfolk_unreachable"


# --- AC-2, AC-3, EC-1: putting a contact in ---------------------------------------------------------------------------


def test_notes30_ac2_as_name_the_note_gets_a_reference_and_its_contact_address(client, operator, linked):
    note = new_note(client, title="Anrufe")
    done = insert(client, note["id"]).json()
    assert done["name"] == "Cleo Example" and done["image"] is None
    assert doc_contacts.REFERENCE.match(done["ref"])
    assert done["href"] == f"{FOLK}/?k={CLEO}#nexnotes-contact={done['ref']}"
    assert doc_contacts.reference_of(done["href"]) == done["ref"]
    with SessionLocal() as db:
        row = db.get(NoteContact, done["ref"])
        assert row is not None and row.owner_id == operator.id and row.contact_id == CLEO
        assert row.name == "Cleo Example" and row.photo and row.photo_tag == "tag-1"
        assert db.get(NoteContactNote, (done["ref"], note["id"])) is not None
    assert insert(client, note["id"], contact="unknown").json()["detail"]["code"] == "contact_not_found"


def test_notes30_ac3_as_card_the_photo_becomes_an_attachment_of_the_note(client, operator, linked):
    note, done = put_in(client, operator, card=True)
    assert done["image"]
    files = client.get(f"/api/notes/{note['id']}/attachments").json()
    assert any(item["id"] == done["image"] for item in (files.get("attachments") or files.get("items") or files))
    seen = client.get(f"/api/attachments/{done['image']}/view")
    assert seen.status_code == 200 and seen.content[:4] == b"RIFF"
    # Without a photo in nexfolk a card has none.
    plain = insert(client, note["id"], contact=BEA, card=True).json()
    assert plain["image"] is None


def test_notes30_ec1_a_locked_note_or_a_read_right_takes_no_contact(client, operator, linked):
    note = new_note(client, title="Geheim")
    with SessionLocal() as db:
        from app.models import Note

        db.get(Note, note["id"]).locked = True
        db.commit()
    refused = insert(client, note["id"])
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "note_locked"
    assert linked.requests == []
    reader = make_account("lena")
    shared = new_note(client, title="Geteilt")
    share(client, "note", shared["id"], reader, "read")
    connect_nexfolk(reader.id)
    with new_client(reader) as lena:
        assert insert(lena, shared["id"]).status_code == 404


# --- AC-4, AC-5, EC-8: reading back -----------------------------------------------------------------------------------


def test_notes30_ac4_the_contacts_come_current_from_nexfolk_one_question_per_owner(client, operator, linked):
    note, cleo = put_in(client, operator)
    bea = insert(client, note["id"], contact=BEA, card=True).json()
    as_card(note["id"], operator.id, bea["name"], bea["href"], bea["image"])
    contacts.forget()
    before = linked.asked("/api/v1/cards")
    linked.cards[CLEO] = {**linked.cards[CLEO], "phones": [{"kind": "work", "value": "+49 89 7654321"}]}
    found = resolve(client, note["id"], cleo["ref"], bea["ref"])
    assert found[cleo["ref"]]["state"] == "live" and found[bea["ref"]]["state"] == "live"
    assert found[cleo["ref"]]["phones"] == [{"kind": "work", "value": "+49 89 7654321"}]
    assert found[cleo["ref"]]["open"] == f"{FOLK}/?k={CLEO}" and found[cleo["ref"]]["photo"] is True
    assert found[bea["ref"]]["photo"] is False
    # EC-8: both contacts in one question; a second opening within the minute asks nothing.
    assert linked.asked("/api/v1/cards") == before + 1
    resolve(client, note["id"], cleo["ref"], bea["ref"])
    assert linked.asked("/api/v1/cards") == before + 1
    # The photo only when nexfolk names a new tag.
    photos = linked.asked(f"/api/v1/cards/{CLEO}/photo")
    contacts.forget()
    resolve(client, note["id"], cleo["ref"])
    assert linked.asked(f"/api/v1/cards/{CLEO}/photo") == photos
    linked.cards[CLEO] = {**linked.cards[CLEO], "photo": "tag-2", "name": "Cleo Neu"}
    contacts.forget()
    assert resolve(client, note["id"], cleo["ref"])[cleo["ref"]]["name"] == "Cleo Neu"
    assert linked.asked(f"/api/v1/cards/{CLEO}/photo") == photos + 1
    picture = client.get(f"/api/notes/{note['id']}/contacts/{cleo['ref']}/photo")
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/webp"


def test_notes30_ac5_the_name_and_photo_stay_while_nexfolk_cannot_be_asked(client, operator, linked):
    note, done = put_in(client, operator)
    contacts.forget()
    linked.down = True
    found = resolve(client, note["id"], done["ref"])[done["ref"]]
    assert found["state"] == "fallback" and found["reason"] == "unreachable"
    assert found["name"] == "Cleo Example" and found["photo"] is True and found["phones"] == []
    assert client.get(f"/api/notes/{note['id']}/contacts/{done['ref']}/photo").status_code == 200
    # EC-4: gone in nexfolk (trash, a book not given).
    linked.down = False
    del linked.cards[CLEO]
    contacts.forget()
    gone = resolve(client, note["id"], done["ref"])[done["ref"]]
    assert gone["state"] == "fallback" and gone["reason"] == "gone" and gone["name"] == "Cleo Example"


# --- AC-6, EC-2, EC-3, EC-5: who sees what ----------------------------------------------------------------------------


def test_notes30_ac6_a_member_the_note_is_shared_with_sees_the_contact_without_nexfolk(client, operator, linked):
    note, done = put_in(client, operator, card=True)
    lena = make_account("lena")
    share(client, "note", note["id"], lena, "read")
    with new_client(lena) as reader:
        assert reader.get("/api/contacts/status").json() == {"connected": False}
        found = resolve(reader, note["id"], done["ref"])[done["ref"]]
        assert found["state"] == "live" and found["emails"][0]["value"] == "cleo@example.com"
        assert reader.get(f"/api/notes/{note['id']}/contacts/{done['ref']}/photo").status_code == 200
        # Nobody without the note gets anything.
    stranger = make_account("sam")
    with new_client(stranger) as other:
        assert other.get(f"/api/notes/{note['id']}/contacts", params={"ref": done["ref"]}).status_code == 404


def test_notes30_ec2_a_reference_typed_or_copied_by_somebody_else_shows_nothing_until_its_owner_opens(client, operator, linked):
    _note, done = put_in(client, operator)
    lena = make_account("lena")
    with new_client(lena) as writer:
        own = new_note(writer, title="Meins")
        as_name(own["id"], lena.id, "Cleo Example", done["href"])
        assert resolve(writer, own["id"], done["ref"]) == {}
        assert writer.get(f"/api/notes/{own['id']}/contacts/{done['ref']}/photo").status_code == 404
    # In a note of the owner's the owner opens, the reference counts from then on, for everyone who sees it.
    second = new_note(client, title="Zweite")
    as_name(second["id"], operator.id, "Cleo Example", done["href"])
    share(client, "note", second["id"], lena, "read")
    with new_client(lena) as reader:
        assert resolve(reader, second["id"], done["ref"]) == {}
    assert resolve(client, second["id"], done["ref"])[done["ref"]]["state"] == "live"
    with new_client(lena) as reader:
        assert resolve(reader, second["id"], done["ref"])[done["ref"]]["state"] == "live"


def bind(client: TestClient, note_id: str, *refs: str):
    return client.post(f"/api/notes/{note_id}/contacts/bind", json={"refs": list(refs)})


# --- EC-2: copies and pastes carry the contact along (decision of 02.12.2026) -----------------------------------------


def test_notes30_ec2_a_duplicated_note_shows_its_contacts_at_once_also_to_whoever_copied(client, operator, linked):
    note, done = put_in(client, operator, card=True)
    # The owner's own copy.
    mine = client.post(f"/api/notes/{note['id']}/duplicate").json()
    assert resolve(client, mine["id"], done["ref"])[done["ref"]]["state"] == "live"
    # A member it is shared with copies it into her inbox: hers shows the details too, to her and whoever she shares
    # it with, while she may still see the original.
    lena = make_account("lena")
    sam = make_account("sam")
    share(client, "note", note["id"], lena, "read")
    with new_client(lena) as reader:
        hers = reader.post(f"/api/notes/{note['id']}/duplicate").json()
        found = resolve(reader, hers["id"], done["ref"])[done["ref"]]
        assert found["state"] == "live" and found["emails"][0]["value"] == "cleo@example.com"
        assert reader.get(f"/api/notes/{hers['id']}/contacts/{done['ref']}/photo").status_code == 200
        share(reader, "note", hers["id"], sam, "read")
    with new_client(sam) as other:
        assert resolve(other, hers["id"], done["ref"])[done["ref"]]["state"] == "live"
    with SessionLocal() as db:
        assert db.get(NoteContactNote, (done["ref"], hers["id"])).via_id == lena.id
        assert db.get(NoteContactNote, (done["ref"], mine["id"])).via_id is None
    # The owner stops sharing: her copy keeps name and photo only, like any note its owner no longer sees (EC-3).
    unshare(client, "note", note["id"], lena)
    contacts.forget()
    with new_client(lena) as reader:
        found = resolve(reader, hers["id"], done["ref"])[done["ref"]]
        assert found["state"] == "fallback" and found["phones"] == [] and found["name"] == "Cleo Example"
    with new_client(sam) as other:
        assert resolve(other, hers["id"], done["ref"])[done["ref"]]["state"] == "fallback"


def test_notes30_ec2_mcp_duplicate_note_and_a_folder_duplicated_with_notes_carry_the_contacts(client, operator,
                                                                                             linked):
    from .test_notes20 import key_for, ok
    from .test_notes29 import duplicate, folder

    place = folder(client, "Leute")
    note = new_note(client, title="Anrufe", folder_id=place)
    done = insert(client, note["id"]).json()
    as_name(note["id"], operator.id, done["name"], done["href"])
    copy = ok(client, key_for(operator), "duplicate_note", note_id=note["id"])
    assert resolve(client, copy["id"], done["ref"])[done["ref"]]["state"] == "live"
    lena = make_account("lena")
    share(client, "folder", place, lena, "read")
    with new_client(lena) as reader:
        made = duplicate(reader, place, "Meine Leute", with_notes=True)
        assert made.status_code == 201, made.text
        # The note and its copy by MCP beside it, both copied.
        hers = [item for item in reader.get("/api/notes").json() if item["folder_id"] == made.json()["folder"]["id"]]
        assert len(hers) == 2
        for one in hers:
            assert resolve(reader, one["id"], done["ref"])[done["ref"]]["state"] == "live"


def test_notes30_ec2_a_contact_pasted_by_somebody_who_sees_it_elsewhere_is_bound(client, operator, linked):
    note, done = put_in(client, operator)
    lena = make_account("lena")
    share(client, "note", note["id"], lena, "read")
    with new_client(lena) as writer:
        own = new_note(writer, title="Meins")
        as_name(own["id"], lena.id, "Cleo Example", done["href"])
        # Before the browser says it was pasted: nothing but the link.
        assert resolve(writer, own["id"], done["ref"]) == {}
        answer = bind(writer, own["id"], done["ref"], "B" * 22)
        assert answer.status_code == 200 and answer.json() == {"bound": [done["ref"]]}
        assert resolve(writer, own["id"], done["ref"])[done["ref"]]["state"] == "live"
        # Once more changes nothing.
        assert bind(writer, own["id"], done["ref"]).json() == {"bound": [done["ref"]]}
    with SessionLocal() as db:
        assert db.get(NoteContactNote, (done["ref"], own["id"])).via_id == lena.id
    # The owner pastes into a note of his own: his own, as when he opens it.
    second = new_note(client, title="Zweite")
    assert bind(client, second["id"], done["ref"]).json() == {"bound": [done["ref"]]}
    with SessionLocal() as db:
        assert db.get(NoteContactNote, (done["ref"], second["id"])).via_id is None


def test_notes30_ec2_a_paste_binds_nothing_for_somebody_who_never_saw_or_no_longer_sees_the_contact(client, operator,
                                                                                                 linked):
    note, done = put_in(client, operator)
    sam = make_account("sam")
    with new_client(sam) as stranger:
        # The reference alone (found in an old copy of the text, a guest page) opens nothing.
        own = new_note(stranger, title="Fremd")
        as_name(own["id"], sam.id, "Cleo Example", done["href"])
        assert bind(stranger, own["id"], done["ref"]).json() == {"bound": []}
        assert resolve(stranger, own["id"], done["ref"]) == {}
        assert stranger.get(f"/api/notes/{own['id']}/contacts/{done['ref']}/photo").status_code == 404
        # Nor into a note of somebody else's.
        assert bind(stranger, note["id"], done["ref"]).status_code == 404
    # Shared once, then no more: from then on a paste binds nothing.
    lena = make_account("lena")
    share(client, "note", note["id"], lena, "read")
    with new_client(lena) as writer:
        before = new_note(writer, title="Vorher")
        assert bind(writer, before["id"], done["ref"]).json() == {"bound": [done["ref"]]}
    unshare(client, "note", note["id"], lena)
    contacts.forget()
    with new_client(lena) as writer:
        after = new_note(writer, title="Nachher")
        assert bind(writer, after["id"], done["ref"]).json() == {"bound": []}
        assert resolve(writer, after["id"], done["ref"]) == {}
        # What she bound while she could see it keeps name and photo, without the details.
        assert resolve(writer, before["id"], done["ref"])[done["ref"]]["state"] == "fallback"
    # Nor does a member who may only read the note it is pasted into.
    share(client, "note", note["id"], lena, "read")
    reading = new_note(client, title="Nur lesen")
    share(client, "note", reading["id"], lena, "read")
    with new_client(lena) as reader:
        assert bind(reader, reading["id"], done["ref"]).status_code == 404


def test_notes30_ec3_when_the_owner_may_not_see_the_note_any_more_only_the_fallback(client, operator, linked):
    lena = make_account("lena")
    note = new_note(client, title="Familie")
    share(client, "note", note["id"], lena, "edit")
    connect_nexfolk(lena.id)
    with new_client(lena) as writer:
        done = insert(writer, note["id"]).json()
    as_name(note["id"], lena.id, done["name"], done["href"])
    assert resolve(client, note["id"], done["ref"])[done["ref"]]["state"] == "live"
    unshare(client, "note", note["id"], lena)
    contacts.forget()
    found = resolve(client, note["id"], done["ref"])[done["ref"]]
    assert found["state"] == "fallback" and found["phones"] == [] and found["name"] == "Cleo Example"


def test_notes30_ec5_an_unknown_reference_opens_nothing(client, operator, linked):
    note = new_note(client, title="Getippt")
    forged = "A" * 22
    as_name(note["id"], operator.id, "Fremd", f"{FOLK}/?k={CLEO}#nexnotes-contact={forged}")
    assert resolve(client, note["id"], forged, "not a reference") == {}
    assert linked.requests == []


# --- AC-7, AC-8, EC-6: guests, exports, programs ----------------------------------------------------------------------


def test_notes30_ac7_a_guest_sees_name_details_and_card_but_no_way_into_nexfolk(client, operator, linked):
    note, done = put_in(client, operator)
    card = insert(client, note["id"], card=True).json()
    as_card(note["id"], operator.id, card["name"], card["href"], card["image"])
    link = make_link(client, note["id"])
    visitor = TestClient(client.app)
    page = visitor.get(link["path"])
    assert page.status_code == 200
    text = page.text
    assert 'class="contact" tabindex="0">Cleo Example<span class="pop"' in text
    assert 'href="tel:+49301234567"' in text and 'href="mailto:cleo@example.com"' in text
    assert "Example Ltd" in text and 'class="contact-card"' in text
    assert FOLK not in text and "nexnotes-contact" not in text and "<script" not in text
    photo = text.split('class="face" src="')[1].split('"')[0]
    assert photo == f"{link['path']}/k/{done['ref']}"
    assert visitor.get(photo).status_code == 200
    assert visitor.get(f"{link['path']}/k/{'B' * 22}").status_code == 404
    # nexfolk away: name and photo as kept, and why.
    linked.down = True
    contacts.forget()
    later = visitor.get(link["path"], headers={"Accept-Language": "de"}).text
    assert "Cleo Example" in later and "Die Kontaktdaten lassen sich gerade nicht abrufen." in later
    assert "+49 30 1234567" not in later


def test_notes30_ac5_a_guest_waits_three_seconds_at_most_for_nexfolk_then_gets_name_and_photo(client, operator, linked,
                                                                                              monkeypatch):
    """Decision of 02.12.2026: the page of a link for guests asks nexfolk with at most GUEST_SECONDS, all questions
    together; a member's question keeps the module's own limit."""
    assert contacts.GUEST_SECONDS == 3.0
    lena = make_account("lena")
    note = new_note(client, title="Familie")
    share(client, "note", note["id"], lena, "edit")
    connect_nexfolk(lena.id)
    mine = insert(client, note["id"]).json()
    with new_client(lena) as writer:
        hers = insert(writer, note["id"], contact=BEA).json()
    as_name(note["id"], operator.id, mine["name"], mine["href"])
    as_name(note["id"], lena.id, hers["name"], hers["href"])
    contacts.forget()
    limits: list[float] = []
    real_call = nexverbinden.call

    def call(store, config, *args, **kwargs):
        limits.append(config.seconds)
        return real_call(store, config, *args, **kwargs)

    monkeypatch.setattr(nexverbinden, "call", call)
    # A member: the module's limit.
    resolve(client, note["id"], mine["ref"], hers["ref"])
    assert limits and set(limits) == {10.0}
    # A guest: three seconds at most, for every question.
    contacts.forget()
    limits.clear()
    link = make_link(client, note["id"])
    visitor = TestClient(client.app)
    page = visitor.get(link["path"]).text
    assert limits and max(limits) <= 3.0
    assert "+49 30 1234567" in page
    # nexfolk is slow: the first question uses up the three seconds (the stand-in answers all the same; nexfolk itself
    # would be cut off by the limit above), the second is not asked at all and shows name and photo from the note.
    contacts.forget()
    limits.clear()
    clock = [1000.0]
    monkeypatch.setattr(contacts.time, "monotonic", lambda: clock[0])
    slow = linked.handle

    def handle(request):
        clock[0] += 3.5
        return slow(request)

    monkeypatch.setattr(linked, "handle", handle)
    monkeypatch.setattr(reach, "TRANSPORT", httpx.MockTransport(handle))
    later = visitor.get(link["path"], headers={"Accept-Language": "de"}).text
    assert len(limits) == 1
    bea = later.split(">Bea Beispiel<span", 1)[1].split("</span></span></span>", 1)[0]
    assert "Die Kontaktdaten lassen sich gerade nicht abrufen." in bea


def test_notes30_ac8_markdown_plain_text_api_mcp_and_pdf_carry_the_name(client, operator, linked):
    note, done = put_in(client, operator)
    card = insert(client, note["id"], card=True).json()
    as_card(note["id"], operator.id, card["name"], card["href"], card["image"])
    doc = stored_doc(note["id"])
    markdown = notedoc.to_markdown(doc)
    assert f"Ruf [Cleo Example]({done['href']}) an." in markdown
    assert f"[Cleo Example]({card['href']})" in markdown
    plain = notedoc.to_plain(doc)
    assert plain.splitlines() == ["Ruf Cleo Example an.", "Cleo Example"]
    made = client.post("/api/connections/keys", json={"kind": "mcp", "name": "Desk", "right": "read"})
    secret = made.json()["secret"]
    assert f"[Cleo Example]({done['href']})" in ok(client, secret, "read_note", note_id=note["id"])["markdown"]
    api = client.post("/api/connections/keys", json={"kind": "api", "name": "Script", "right": "read"}).json()["secret"]
    answer = TestClient(client.app).get(f"/api/v1/notes/{note['id']}", headers={"Authorization": f"Bearer {api}"})
    assert answer.status_code == 200 and f"[Cleo Example]({done['href']})" in answer.json()["markdown"]
    # The PDF draws the card from what the note keeps, without asking nexfolk.
    from app.services import export, export_pdf

    before = len(linked.requests)
    with SessionLocal() as db:
        from app.models import Note

        data = export.note_data(db, db.get(Note, note["id"]))
    assert list(data.contact_pictures) == [card["image"]]
    from pathlib import Path
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as folder:
        source = export_pdf.document(data, export.WORDS["de"], "de", Path(folder))
        assert "Cleo Example" in source and f"contact-{card['image']}.webp" in source
        assert (Path(folder) / f"contact-{card['image']}.webp").is_file()
    assert len(linked.requests) == before


def test_notes30_ec6_markdown_written_back_keeps_the_contact(client, operator, linked):
    _note, done = put_in(client, operator)
    back = notedoc.from_markdown(f"Ruf [Cleo Example]({done['href']}) an.\n\n[Cleo Example]({done['href']})\n")
    assert doc_contacts.contact_refs(back) == [done["ref"]]
    marks = back["content"][0]["content"][1]["marks"]
    assert marks == [{"type": "link", "attrs": {**marks[0]["attrs"], "href": done["href"]}}]


def test_notes30_ac10_the_format_stays_nexnotes_doc_1(client, operator, linked):
    """No node, mark or attribute of its own: a contact is a link and a link card the format knew before; the server's
    cleaning keeps both with their contact address."""
    href = f"{FOLK}/?k={CLEO}#nexnotes-contact={'Q' * 22}"
    doc = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "Cleo", "marks": [{"type": "link", "attrs": {"href": href}}]}]},
        {"type": "linkPreview", "attrs": {"href": href, "title": "Cleo", "site": "nexfolk", "image": "I" * 22}}]}
    cleaned = notedoc.clean_doc(doc)
    assert cleaned["content"][0]["content"][0]["marks"][0]["attrs"]["href"] == href
    assert cleaned["content"][1]["attrs"]["href"] == href and cleaned["content"][1]["type"] == "linkPreview"
    assert doc_contacts.contact_refs(notedoc.from_json(cleaned)) == ["Q" * 22]
    assert notedoc.FORMAT == 1
    # Neither a link elsewhere nor a contact address with a scheme a note does not allow is a contact.
    assert doc_contacts.reference_of("https://example.com/#nexnotes-contact=x") is None
    assert doc_contacts.reference_of(f"javascript:alert(1)#nexnotes-contact={'Q' * 22}") is None
