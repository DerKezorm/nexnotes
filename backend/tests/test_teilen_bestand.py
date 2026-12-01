"""The shared module teilen (1.3.0) on a database of 1.2.1: nothing shared gets lost, no address breaks.

The database of before is made in place of the test one: shares by the levels of before (``write``), read links that
kept only the hash of their token (no column ``token_enc``), a paired device. Then the app starts exactly like a
container after an update (the lifespan: tables, columns, the migrations owed). Afterwards:

- every share is still there, with the same person, thing and right; ``write`` is stored as ``edit`` (once, at the start
  that adds ``read_links.token_enc``);
- the page and the module's routes say ``edit``; the routes of before for the app (contract 0.6), its sync, ``/api/v1``
  and MCP still say ``write``;
- the address of every read link of before still opens its note; the dialog says it cannot show it (``readable``
  false) and "New address" gives one that can be copied again, while the old one stops.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db import SessionLocal, engine
from app.main import app
from app.models import Account, Setting
from app.models_shares import Share
from app.services import search, shares

from .conftest import make_account, new_client
from .test_notes3 import new_note
from .test_notes13 import make_folder, share
from .test_notes13_link import make_link
from .test_notes24 import paired


@pytest.fixture(autouse=True)
def links_on() -> Iterator[None]:
    with SessionLocal() as db:
        db.merge(Setting(key="share_links", value=True))
        db.commit()
    shares.LINK_BRAKE.forget()
    yield
    # The tests after this one get the tables of the search index back (their database is this one).
    search.ensure_schema()


def _as_before() -> None:
    """The database as 1.2.1 left it: ``write`` for editing, read links without their sealed token."""
    with engine.begin() as connection:
        connection.execute(text("UPDATE shares SET level = 'write' WHERE level = 'edit'"))
        connection.execute(text("ALTER TABLE read_links DROP COLUMN token_enc"))
    engine.dispose()


def _start() -> None:
    """A new process on the old database: the start of a container after the update."""
    search._ready = False
    with TestClient(app, base_url="http://testserver"):
        pass


def _stored() -> list[tuple[int, int, str | None, str | None, str]]:
    with SessionLocal() as db:
        return sorted((row.owner_id, row.account_id, row.note_id, row.folder_id, row.level)
                      for row in db.scalars(select(Share)))


def _levels_in_store() -> list[str]:
    with engine.connect() as connection:
        return sorted(row[0] for row in connection.execute(text("SELECT level FROM shares")))


def test_teilen_bestand_shares_and_read_links_of_1_2_1_survive_the_update(client, operator) -> None:
    anna = make_account("anna")
    lena = make_account("lena")
    family = make_folder(client, "Familie")
    soup = new_note(client, title="Linsensuppe", markdown="rote Linsen")
    packing = new_note(client, title="Packliste")
    share(client, "folder", family, anna, "write")
    share(client, "note", soup["id"], lena, "read")
    share(client, "note", packing["id"], lena, "write")
    old_link = make_link(client, soup["id"])
    device = paired(client)
    with new_client(anna) as as_anna:
        anna_device = paired(as_anna, "Anna's iPhone")
    before = _stored()

    _as_before()
    assert _levels_in_store() == ["read", "write", "write"]
    _start()

    # Nothing lost; "write" is "edit" now, in the database itself.
    assert [(*row[:4], "write" if row[4] == "edit" else row[4]) for row in _stored()] == \
        [(*row[:4], "write" if row[4] == "edit" else row[4]) for row in before]
    assert _levels_in_store() == ["edit", "edit", "read"]

    # The page and the module's routes say "edit".
    dialog = client.get(f"/api/sharing/folder/{family}")
    assert dialog.status_code == 200, dialog.text
    assert [(row["person"]["id"], row["level"]) for row in dialog.json()["people"]] == [(anna.id, "edit")]
    with new_client(anna) as as_anna:
        listed = as_anna.get("/api/shares/with-me").json()
        assert [(item["title"], item["level"]) for group in listed["groups"] for item in group["items"]] == \
            [("Familie", "edit")]

    # The routes of before for the app still say "write" (nexnotes-ios 1.0, contract 0.6).
    old = device.get(f"/shares/note/{packing['id']}").json()
    assert [(person["id"], person["level"], person["email"]) for person in old["people"]] == [(lena.id, "write", "")]
    shared = anna_device.get("/shared").json()
    assert [item["level"] for group in shared["groups"] for item in group["items"]] == ["write"]
    assert anna_device.get("/changes").json()["folders"][0]["right"] == "write"

    # The read link of before: its address still opens the note, but cannot be shown again.
    with TestClient(app, base_url="http://testserver") as guest:
        assert "rote Linsen" in guest.get(old_link["path"]).text
        link = client.get(f"/api/sharing/note/{soup['id']}").json()["guest"]["link"]
        assert link["readable"] is False and link["url"] is None and link["holds"] is True
        assert "path" not in client.get("/api/read-links").json()[0]
        # "New address": one that can be copied again; the old one stops.
        renewed = client.post(f"/api/sharing/note/{soup['id']}/guest-link/renew")
        assert renewed.status_code == 200, renewed.text
        url = renewed.json()["guest"]["link"]["url"]
        assert url and url.split("/l/")[1] != old_link["path"][3:]
        assert guest.get(old_link["path"]).status_code == 404
        assert "rote Linsen" in guest.get("/l/" + url.split("/l/")[1]).text
        again = client.get(f"/api/sharing/note/{soup['id']}").json()["guest"]["link"]
        assert again["url"] == url and again["readable"] is True
        assert client.get("/api/read-links").json()[0]["path"] == "/l/" + url.split("/l/")[1]


def test_teilen_bestand_the_rename_runs_once_and_write_restored_later_still_counts_as_edit(client, operator) -> None:
    anna = make_account("anna")
    note = new_note(client, title="Einkauf")
    share(client, "note", note["id"], anna, "write")
    _as_before()
    _start()
    assert _levels_in_store() == ["edit"]
    # A share that says "write" again (an older backup put back without a new column): it still lets Anna write,
    # and the module shows it as "edit".
    with engine.begin() as connection:
        connection.execute(text("UPDATE shares SET level = 'write'"))
    _start()
    assert _levels_in_store() == ["write"]
    with new_client(anna) as as_anna:
        head: dict[str, Any] = as_anna.get(f"/api/notes/{note['id']}").json()
        assert head["level"] == "edit"
    dialog = client.get(f"/api/sharing/note/{note['id']}").json()
    assert [row["level"] for row in dialog["people"]] == ["edit"]
    with SessionLocal() as db:
        assert db.get(Account, anna.id) is not None
