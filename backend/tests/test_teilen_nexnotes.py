"""NOTES-13 Teilen through the shared module teilen (1.3.0): what is nexnotes' own beside the module's contract tests
(``tests/nexteilen/``).

- Folders and notes are shared with ``read`` or ``edit``; there is no ``manage`` (AC-11: nobody passes it on).
- A share of a folder reaches everything in it and below (AC-2), whichever way it was made.
- Nobody's address goes to others, also not on the routes of before; an address finds only whole.
- A new share mails the person once, with a button to the note or to the folder under "Mit mir geteilt".
- The link for guests is a note's read link (``/l/<token>``): without a last day or with one, the same address again,
  the routes of before show it (``path``, ``expires_on`` null for none); folders have none.
- The routes of before for nexnotes-ios (contract 0.6) take ``write`` and answer ``write``.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import Setting
from app.services import shares
from app.vendor.nexpost.testing import catch_mail

from .conftest import make_account, new_client
from .test_notes3 import new_note
from .test_notes13 import make_folder
from .test_notes24 import paired


@pytest.fixture(autouse=True)
def links_on() -> Iterator[None]:
    with SessionLocal() as db:
        db.merge(Setting(key="share_links", value=True))
        db.commit()
    shares.LINK_BRAKE.forget()
    yield
    shares.LINK_BRAKE.forget()


@pytest.fixture
def visitor() -> Iterator[TestClient]:
    with TestClient(app, base_url="http://testserver") as guest:
        yield guest


def _put(client: TestClient, kind: str, thing: str, person: int, level: str) -> dict:
    answer = client.put(f"/api/sharing/{kind}/{thing}/people/{person}", json={"level": level})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_teilen_folders_and_notes_offer_read_and_edit_and_the_inbox_nothing(client, operator) -> None:
    family = make_folder(client, "Familie")
    note = new_note(client, title="Linsensuppe")
    for kind, thing in (("folder", family), ("note", note["id"])):
        dialog = client.get(f"/api/sharing/{kind}/{thing}").json()
        assert dialog["levels"] == ["read", "edit"] and dialog["default_level"] == "read"
        assert dialog["owner"]["id"] == operator.id and dialog["me"]["level"] == "owner"
    assert client.get(f"/api/sharing/folder/{family}").json()["guest"]["offered"] is False
    assert client.get(f"/api/sharing/note/{note['id']}").json()["guest"]["offered"] is True
    assert client.get(f"/api/sharing/note/{note['id']}").json()["thing"]["name"] == "Linsensuppe"
    refused = client.put(f"/api/sharing/folder/{family}/people/{operator.id + 99}", json={"level": "manage"})
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "share_level_invalid"


def test_teilen_a_shared_folder_reaches_its_notes_and_lowering_takes_writing_away(client, operator) -> None:
    anna = make_account("anna")
    family = make_folder(client, "Familie")
    inside = new_note(client, title="Hotel", folder_id=family)
    below = make_folder(client, "Flüge", family)
    deeper = new_note(client, title="Flug", folder_id=below)
    _put(client, "folder", family, anna.id, "edit")
    with new_client(anna) as as_anna:
        for note in (inside, deeper):
            head = as_anna.get(f"/api/notes/{note['id']}").json()
            assert head["level"] == "edit" and head["can_write"] is True
        # The note itself is shared through its folder: its own dialog is not Anna's to see, nor to leave.
        assert as_anna.get(f"/api/sharing/note/{inside['id']}").status_code == 404
        _put(client, "folder", family, anna.id, "read")
        head = as_anna.get(f"/api/notes/{inside['id']}").json()
        assert head["level"] == "read" and head["can_write"] is False
        # Leaving through the module: the folder and everything in it is gone for Anna, the owner keeps it.
        assert as_anna.delete(f"/api/sharing/folder/{family}/people/{anna.id}").status_code == 204
        assert as_anna.get(f"/api/notes/{deeper['id']}").status_code == 404
        assert as_anna.get("/api/shares/with-me").json()["notices"] == []
    assert client.get(f"/api/notes/{deeper['id']}").status_code == 200


def test_teilen_a_note_or_folder_in_the_trash_is_left_as_before_the_module(client, operator) -> None:
    """teilen 0.1.1: the owner put the note (the folder) into the trash; whoever still holds a share leaves it, on the
    module's way and the one of before, as nexnotes allowed before the module. Who holds none learns nothing."""
    anna = make_account("anna")
    lena = make_account("lena")
    note = new_note(client, title="Geschenke")
    family = make_folder(client, "Familie")
    _put(client, "note", note["id"], anna.id, "edit")
    _put(client, "folder", family, anna.id, "read")
    assert client.delete(f"/api/notes/{note['id']}").status_code == 204
    assert client.delete(f"/api/folders/{family}").status_code == 200
    with new_client(lena) as as_lena:
        assert as_lena.delete(f"/api/sharing/note/{note['id']}/people/{lena.id}").status_code == 404
    with new_client(anna) as as_anna:
        assert as_anna.delete(f"/api/sharing/note/{note['id']}/people/{anna.id}").status_code == 204
        assert as_anna.delete(f"/api/shares/with-me/folder/{family}").status_code == 204
        # Gone for Anna only: a second time finds nothing, and no notice "… hat das Teilen beendet".
        assert as_anna.delete(f"/api/sharing/note/{note['id']}/people/{anna.id}").status_code == 404
        assert as_anna.get("/api/shares/with-me").json()["notices"] == []
    # Back from the trash, the owner's note and folder are shared with nobody.
    assert client.post(f"/api/notes/{note['id']}/restore").status_code == 200
    assert client.get(f"/api/sharing/note/{note['id']}").json()["people"] == []
    with new_client(anna) as as_anna:
        assert as_anna.get(f"/api/notes/{note['id']}").status_code == 404


def test_teilen_taking_back_leaves_the_notice_of_before(client, operator) -> None:
    anna = make_account("anna")
    note = new_note(client, title="Einkauf")
    _put(client, "note", note["id"], anna.id, "read")
    dialog = client.delete(f"/api/sharing/note/{note['id']}/people/{anna.id}")
    assert dialog.status_code == 200 and dialog.json()["people"] == []
    with new_client(anna) as as_anna:
        notices = as_anna.get("/api/shares/with-me").json()["notices"]
        assert [(notice["reason"], notice["title"], notice["owner"]) for notice in notices] == \
            [("ended", "Einkauf", "Tester")]


def test_teilen_people_never_carry_an_address_and_an_address_finds_only_whole(client, operator) -> None:
    anna = make_account("anna")
    make_account("lena")
    people = client.get("/api/sharing/people").json()["people"]
    assert [person["name"] for person in people] == ["Anna", "Lena"]
    assert all("@" not in str(value) for person in people for value in person.values())
    assert [p["id"] for p in client.get("/api/sharing/people", params={"address": "ANNA@example.com"}).json()["people"]] \
        == [anna.id]
    assert client.get("/api/sharing/people", params={"address": "annabel@example.com"}).json()["people"] == []
    # The routes of before: no address either, and a part of one finds nobody.
    assert client.get("/api/shares/people", params={"q": "anna@exa"}).json() == []
    found = client.get("/api/shares/people", params={"q": "anna@example.com"}).json()
    assert [(person["id"], person["email"]) for person in found] == [(anna.id, "")]
    device = paired(client)
    assert [(person["id"], person["email"]) for person in device.get("/people", q="ann").json()["people"]] == \
        [(anna.id, "")]


def test_teilen_a_new_share_mails_once_with_a_button_to_the_thing(client, operator) -> None:
    anna = make_account("anna")
    family = make_folder(client, "Familie")
    note = new_note(client, title="Linsensuppe")
    with catch_mail() as caught:
        _put(client, "folder", family, anna.id, "read")
        _put(client, "folder", family, anna.id, "edit")
        client.delete(f"/api/sharing/folder/{family}/people/{anna.id}")
        _put(client, "note", note["id"], anna.id, "read")
    assert [letter.to for letter in caught.queued] == ["anna@example.com", "anna@example.com"]
    assert f"/shared/folder/{family}" in caught.queued[0].text and "Familie" in caught.queued[0].subject
    assert f"/notes/{note['id']}" in caught.queued[1].text and "Linsensuppe" in caught.queued[1].subject


def test_teilen_the_mail_of_a_share_is_the_accounts_choice_on_until_switched_off(client, operator) -> None:
    """teilen 0.1.3, decision 8: My account › Notifications holds the switch (``preferences["share_mail"]``); off, the
    share holds without a mail; the other choices in ``preferences`` stay."""
    anna = make_account("anna")
    with new_client(anna) as her:
        assert her.get("/api/auth/me").json()["share_mail"] is True
        assert her.put("/api/me/paper", json={"paper": "lined"}).status_code == 200
        assert her.put("/api/me/share-mail", json={"on": "no"}).status_code == 422
        answer = her.put("/api/me/share-mail", json={"on": False})
        assert answer.status_code == 200 and answer.json()["share_mail"] is False
        assert answer.json()["paper"] == "lined"
        assert her.get("/api/auth/me").json()["share_mail"] is False
        family = make_folder(client, "Familie")
        with catch_mail() as caught:
            _put(client, "folder", family, anna.id, "read")
        assert caught.queued == []
        assert her.get(f"/api/shared-folders/{family}").status_code == 200
        assert her.put("/api/me/share-mail", json={"on": True}).json()["share_mail"] is True
        with catch_mail() as caught:
            _put(client, "note", new_note(client, title="Linsensuppe")["id"], anna.id, "read")
        assert [letter.to for letter in caught.queued] == ["anna@example.com"]


def test_teilen_the_app_of_before_shares_with_write_and_hears_write(client, operator) -> None:
    anna = make_account("anna")
    device = paired(client)
    note = new_note(client, title="Packliste")
    with catch_mail() as caught:
        answer = device.put(f"/shares/note/{note['id']}/people/{anna.id}", {"level": "write"})
    assert answer.status_code == 200, answer.text
    assert [(person["id"], person["level"], person["email"]) for person in answer.json()["people"]] == \
        [(anna.id, "write", "")]
    assert [letter.to for letter in caught.queued] == ["anna@example.com"]
    # The module sees the same share as "edit"; the app's new routes are the module's.
    assert [row["level"] for row in device.get(f"/sharing/note/{note['id']}").json()["people"]] == ["edit"]
    assert "shares" in device.get("/hello").json()["features"]
    assert "sharing" in device.get("/hello").json()["features"]
    with new_client(anna) as as_anna:
        anna_device = paired(as_anna, "Anna's iPhone")
        assert [item["level"] for group in anna_device.get("/shared").json()["groups"] for item in group["items"]] \
            == ["write"]
        assert [item["level"] for group in as_anna.get("/api/shares/with-me").json()["groups"]
                for item in group["items"]] == ["edit"]


def test_teilen_the_read_link_is_the_link_for_guests_and_can_be_copied_again(client, operator, visitor) -> None:
    note = new_note(client, title="Linsensuppe", markdown="rote Linsen")
    made = client.put(f"/api/sharing/note/{note['id']}/guest-link", json={"expires_on": None})
    assert made.status_code == 200, made.text
    link = made.json()["guest"]["link"]
    assert link["url"].startswith("http://testserver/l/") and link["expires_on"] is None and link["readable"]
    path = link["url"].removeprefix("http://testserver")
    page = visitor.get(path).text
    # Without a last day the page names none.
    assert "rote Linsen" in page and "valid until" not in page
    # The same address again, in the dialog and in "Mein Konto" (the route of before), without a last day.
    assert client.get(f"/api/sharing/note/{note['id']}").json()["guest"]["link"]["url"] == link["url"]
    listed = client.get("/api/read-links").json()
    assert [(item["path"], item["expires_on"], item["expires_at"], item["expired"]) for item in listed] == \
        [(path, None, None, False)]
    # A last day: the address stays.
    dated = client.put(f"/api/sharing/note/{note['id']}/guest-link", json={"expires_on": "2099-12-31"}).json()
    assert dated["guest"]["link"]["url"] == link["url"] and dated["guest"]["link"]["expires_on"] == "2099-12-31"
    assert client.get("/api/read-links").json()[0]["expires_on"] == "2099-12-31"
    assert "valid until Dec 31, 2099" in visitor.get(path).text
    # The operator switches read links off: the page says so; on again, the same address works again.
    with SessionLocal() as db:
        db.merge(Setting(key="share_links", value=False))
        db.commit()
    assert visitor.get(path).status_code == 404
    with SessionLocal() as db:
        db.merge(Setting(key="share_links", value=True))
        db.commit()
    assert visitor.get(path).status_code == 200
    # Revoked: gone at once.
    gone = client.delete(f"/api/sharing/note/{note['id']}/guest-link")
    assert gone.status_code == 200 and gone.json()["guest"]["link"] is None
    assert visitor.get(path).status_code == 404
    assert client.get("/api/read-links").json() == []


def test_teilen_a_link_made_by_the_route_of_before_is_the_same_link_in_the_dialog(client, operator, visitor) -> None:
    from .test_notes13_link import make_link

    note = new_note(client, title="Rezept", markdown="Mehl")
    made = make_link(client, note["id"])
    link = client.get(f"/api/sharing/note/{note['id']}").json()["guest"]["link"]
    assert link["url"] == "http://testserver" + made["path"] and link["expires_on"] == made["expires_on"]
    assert "Mehl" in visitor.get(made["path"]).text
