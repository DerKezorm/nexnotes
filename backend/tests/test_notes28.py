"""NOTES-28 MCP: Text ersetzen und Symbole setzen. ``read_note`` shows symbol, colour, paper and ``etag``;
``replace_note`` replaces the whole text on the state it read (a change since is refused like ``/api/v1`` refuses
it); ``set_note_style``, ``set_folder_style`` and ``duplicate_note`` do what the interface and ``/api/v1`` do, with
the same rules for shared, locked and limited."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Account, Folder, Note
from app.models_history import NoteEdit
from app.notedoc import schema as s
from app.services import apitokens, mcp
from app.services.inbox import inbox_for

from .conftest import make_account, new_client
from .notes_live import Live
from .test_notes3 import new_note, stored
from .test_notes20 import fresh_brakes, key_for, markdown_of, ok, refused, tool_names  # noqa: F401


@pytest.fixture
def anna() -> Account:
    return make_account("anna")


@pytest.fixture
def as_anna(anna: Account) -> Iterator[TestClient]:
    with new_client(anna) as browser:
        yield browser
        Live.close_all()


def folder(client: TestClient, name: str, parent: str | None = None, **look: str) -> str:
    answer = client.post("/api/folders", json={"name": name, "parent_id": parent, **look})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def count_notes(account: Account) -> int:
    with SessionLocal() as db:
        return int(db.scalar(select(func.count()).select_from(Note).where(Note.owner_id == account.id)) or 0)


def limited_key(account: Account, folders: list[str]) -> str:
    with SessionLocal() as db:
        _row, token = apitokens.make(db, db.get(Account, account.id), "Ordner-KI", kind="api", level="write",
                                     allow_mcp=True, folder_ids=folders)
    return token


# --- AC-1: read_note shows the look and the etag ------------------------------------------------------------------


def test_notes28_ac1_read_note_shows_symbol_color_paper_and_etag(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Idee", markdown="Text")
    with SessionLocal() as db:
        row = db.get(Note, note["id"])
        row.icon, row.color, row.paper = "lightbulb", "honey", "grid"
        db.commit()
    read = ok(client, token, "read_note", note_id=note["id"])
    assert (read["icon"], read["color"], read["paper"]) == ("lightbulb", "honey", "grid")
    assert isinstance(read["etag"], str) and len(read["etag"]) >= 8
    # The same state as /api/v1 names it.
    with SessionLocal() as db:
        _row, api_token = apitokens.make(db, db.get(Account, operator.id), "n8n", kind="api", level="read")
    v1 = client.get(f"/api/v1/notes/{note['id']}", headers={"Authorization": f"Bearer {api_token}"})
    assert v1.json()["etag"] == read["etag"]


# --- AC-2 to AC-4: replace_note -----------------------------------------------------------------------------------


def test_notes28_ac2_replace_note_replaces_the_text_and_keeps_symbol_folder_tags_and_day_made(client, operator):
    token = key_for(operator, name="Laptop-KI")
    place = folder(client, "Ideen")
    note = new_note(client, title="Alt", markdown="Erster Absatz #idee\n\nZweiter Absatz", folder_id=place)
    with SessionLocal() as db:
        row = db.get(Note, note["id"])
        row.icon, row.color, row.paper = "bug", "red", "lined"
        db.commit()
    before = stored(note["id"])
    read = ok(client, token, "read_note", note_id=note["id"])
    done = ok(client, token, "replace_note", note_id=note["id"], etag=read["etag"],
              text="# Neu\n\nErster Absatz #idee\n\n- [ ] Schritt eins")
    assert done["id"] == note["id"] and done["etag"] != read["etag"]
    text = markdown_of(note["id"])
    assert "Schritt eins" in text and "Zweiter Absatz" not in text and "Erster Absatz" in text
    after = stored(note["id"])
    assert (after.icon, after.color, after.paper, after.folder_id) == ("bug", "red", "lined", place)
    assert after.created_at == before.created_at
    assert ok(client, token, "read_note", note_id=note["id"])["tags"] == ["idee"]
    # The history names the key.
    with SessionLocal() as db:
        vias = {row.via for row in db.scalars(select(NoteEdit).where(NoteEdit.note_id == note["id"]))}
    assert "mcp:Laptop-KI" in vias
    # The new etag is the one to go on with.
    ok(client, token, "replace_note", note_id=note["id"], etag=done["etag"], text="Dritte Fassung")
    assert "Dritte Fassung" in markdown_of(note["id"])


def test_notes28_ac3_a_change_since_reading_is_refused_and_nothing_is_written_or_copied(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Liste", markdown="Milch")
    read = ok(client, token, "read_note", note_id=note["id"])
    ok(client, token, "append_to_note", note_id=note["id"], text="Brot")
    notes_before = count_notes(operator)
    said = refused(client, token, "replace_note", note_id=note["id"], etag=read["etag"], text="Nur Käse")
    assert "changed since you read it" in said and "read_note" in said and "nothing was written" in said
    text = markdown_of(note["id"])
    assert "Brot" in text and "Käse" not in text
    assert count_notes(operator) == notes_before
    # Read again, then it goes.
    fresh = ok(client, token, "read_note", note_id=note["id"])
    ok(client, token, "replace_note", note_id=note["id"], etag=fresh["etag"], text="Nur Käse")
    assert "Käse" in markdown_of(note["id"]) and "Brot" not in markdown_of(note["id"])


def test_notes28_ac4_replace_note_needs_the_etag(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Liste", markdown="Milch")
    for etag in ("", "   "):
        assert "etag" in refused(client, token, "replace_note", note_id=note["id"], etag=etag, text="x")
    assert "Milch" in markdown_of(note["id"])


# --- AC-5, AC-6: set_note_style -----------------------------------------------------------------------------------


def test_notes28_ac5_set_note_style_sets_what_is_given_and_leaves_the_rest(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Fehler", markdown="Absturz")
    done = ok(client, token, "set_note_style", note_id=note["id"], icon="bug", color="red")
    assert (done["icon"], done["color"], done["paper"]) == ("bug", "red", "blank")
    done = ok(client, token, "set_note_style", note_id=note["id"], paper="grid", title="Fehler beim Start")
    assert (done["icon"], done["color"], done["paper"], done["title"]) == ("bug", "red", "grid", "Fehler beim Start")
    assert ok(client, token, "read_note", note_id=note["id"])["title"] == "Fehler beim Start"
    assert stored(note["id"]).title == "Fehler beim Start"
    # Empty takes symbol and colour away.
    done = ok(client, token, "set_note_style", note_id=note["id"], icon="", color="")
    assert (done["icon"], done["color"]) == ("", "")


def test_notes28_ac6_a_wrong_value_changes_nothing(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Fehler", markdown="Absturz")
    ok(client, token, "set_note_style", note_id=note["id"], icon="bug")
    assert "paper" in refused(client, token, "set_note_style", note_id=note["id"], icon="star", paper="wood")
    assert "color" in refused(client, token, "set_note_style", note_id=note["id"], title="Neu", color="#123456")
    assert "Give" in refused(client, token, "set_note_style", note_id=note["id"])
    assert "visible" in refused(client, token, "set_note_style", note_id=note["id"], title="   ")
    after = stored(note["id"])
    assert (after.icon, after.paper, after.title) == ("bug", "blank", "Fehler")


# --- AC-7 to AC-9: set_folder_style -------------------------------------------------------------------------------


def test_notes28_ac7_set_folder_style_renames_and_gives_symbol_and_color(client, operator):
    token = key_for(operator)
    place = folder(client, "App 1")
    done = ok(client, token, "set_folder_style", folder_id=place, name="App 2")
    assert done["name"] == "App 2" and done["icon"] == "folder"
    done = ok(client, token, "set_folder_style", folder_id=place, icon="bug", color="#12ab34")
    assert (done["name"], done["icon"], done["color"]) == ("App 2", "bug", "#12ab34")
    with SessionLocal() as db:
        row = db.get(Folder, place)
        assert (row.name, row.icon, row.color) == ("App 2", "bug", "#12ab34")


def test_notes28_ac8_the_inbox_and_a_taken_name_are_refused(client, operator):
    token = key_for(operator)
    folder(client, "Fehler")
    other = folder(client, "Ideen")
    assert "already there" in refused(client, token, "set_folder_style", folder_id=other, name="fehler")
    assert "inbox" in refused(client, token, "set_folder_style", folder_id="inbox", name="Post")
    assert "must be one of" in refused(client, token, "set_folder_style", folder_id=other, icon="no-such-symbol")
    with SessionLocal() as db:
        assert db.get(Folder, other).name == "Ideen"


def test_notes28_ac9_a_folder_of_somebody_else_is_not_found(client, operator, anna, as_anna):
    from .test_notes13 import share

    token = key_for(operator)
    hers = folder(as_anna, "Annas")
    share(as_anna, "folder", hers, operator, "write")
    assert refused(client, token, "set_folder_style", folder_id=hers, name="Meins") == "Folder not found."
    with SessionLocal() as db:
        assert db.get(Folder, hers).name == "Annas"


# --- AC-10 to AC-12: duplicate_note -------------------------------------------------------------------------------


def test_notes28_ac10_duplicate_note_copies_with_symbol_color_paper_new_title_into_a_folder(client, operator):
    token = key_for(operator, name="Laptop-KI")
    templates = folder(client, "Vorlagen")
    ideas = folder(client, "Ideen")
    template = new_note(client, title="Vorlage Idee", markdown="## In einem Satz\n\n- [ ] offen", folder_id=templates)
    with SessionLocal() as db:
        row = db.get(Note, template["id"])
        row.icon, row.color, row.paper = "lightbulb", "honey", "lined"
        db.commit()
    copy = ok(client, token, "duplicate_note", note_id=template["id"], title="Kopierknopf", folder_id=ideas)
    assert copy["id"] != template["id"] and copy["title"] == "Kopierknopf" and copy["folder"]["id"] == ideas
    assert (copy["icon"], copy["color"], copy["paper"]) == ("lightbulb", "honey", "lined")
    assert "In einem Satz" in markdown_of(copy["id"])
    row = stored(copy["id"])
    assert row.owner_id == operator.id and row.origin == "mcp:Laptop-KI"
    # The original stays as it was.
    original = stored(template["id"])
    assert (original.title, original.folder_id) == ("Vorlage Idee", templates)


def test_notes28_ac11_without_title_and_folder_the_copy_lies_beside_the_original(client, operator):
    token = key_for(operator)
    place = folder(client, "Vorlagen")
    template = new_note(client, title="Vorlage", markdown="x", folder_id=place)
    copy = ok(client, token, "duplicate_note", note_id=template["id"])
    assert copy["folder"]["id"] == place and copy["title"] in ("Vorlage (Kopie)", "Vorlage (Copy)")


def test_notes28_ac12_a_copy_of_somebody_elses_note_is_ones_own_and_never_in_their_folder(
        client, operator, anna, as_anna):
    from .test_notes13 import share

    token = key_for(operator)
    hers = folder(as_anna, "Annas")
    note = new_note(as_anna, title="Rezept", markdown="Mehl", folder_id=hers)
    share(as_anna, "folder", hers, operator, "write")
    copy = ok(client, token, "duplicate_note", note_id=note["id"])
    with SessionLocal() as db:
        inbox = inbox_for(db, operator.id).id
        db.commit()
    assert copy["folder"]["id"] == inbox and stored(copy["id"]).owner_id == operator.id
    # Into her folder it does not go, even with the right to write there.
    assert refused(client, token, "duplicate_note", note_id=note["id"], folder_id=hers) == "Folder not found."


# --- AC-13: rights per tool, levels --------------------------------------------------------------------------------


def test_notes28_ac13_the_new_tools_need_a_key_that_writes_and_ask_with_a_line(client, operator):
    from .test_mcp_module import _asked_lines, _waiting  # noqa: PLC2701

    reader = key_for(operator, level="read")
    names = tool_names(client, reader)
    assert not names & {"replace_note", "set_note_style", "set_folder_style", "duplicate_note"}
    assert "read_note" in names
    place = folder(client, "Ideen")
    note = new_note(client, title="Milch", markdown="x", folder_id=place)
    tools = ("replace_note", "set_note_style", "set_folder_style", "duplicate_note")
    made = client.post("/api/connections/keys", json={"kind": "mcp", "name": "Desk", "right": "write"})
    secret, key_id = made.json()["secret"], made.json()["key"]["id"]
    assert client.put(f"/api/connections/mcp/keys/{key_id}/rights",
                      json={"rights": dict.fromkeys(tools, "ask")}).status_code == 200
    calls = [
        ("replace_note", {"note_id": note["id"], "text": "y", "etag": "abc"}),
        ("set_note_style", {"note_id": note["id"], "icon": "bug"}),
        ("set_folder_style", {"folder_id": place, "name": "Fehler"}),
        ("set_folder_style", {"folder_id": place, "color": "red"}),
        ("duplicate_note", {"note_id": note["id"], "title": "Brot", "folder_id": place}),
    ]
    with SessionLocal() as db:
        db.get(Account, operator.id).language = "de"
        db.commit()
    for waiting in _waiting(client):
        assert client.post(f"/api/connections/mcp/requests/{waiting['id']}/decline").status_code == 200
    assert _asked_lines(client, secret, calls) == [
        "Den Text der Notiz „Milch“ ersetzen",
        "Symbol, Farbe, Papier oder Titel der Notiz „Milch“ ändern",
        "Ordner „Ideen“ in „Fehler“ umbenennen",
        "Symbol oder Farbe des Ordners „Ideen“ ändern",
        "Die Notiz „Milch“ als „Brot“ duplizieren (in „Ideen“)",
    ]
    # Nothing happened while it waits.
    assert stored(note["id"]).icon == ""


# --- Edge cases ----------------------------------------------------------------------------------------------------


def test_notes28_ec1_a_locked_note_is_neither_replaced_styled_nor_copied(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Tresor", markdown="PIN 4711")
    read = ok(client, token, "read_note", note_id=note["id"])
    with SessionLocal() as db:
        db.get(Note, note["id"]).locked = True
        db.commit()
    locked = ok(client, token, "read_note", note_id=note["id"])
    assert "etag" not in locked and "icon" not in locked
    before = count_notes(operator)
    for tool, args in (("replace_note", {"text": "x", "etag": read["etag"]}), ("set_note_style", {"icon": "bug"}),
                       ("duplicate_note", {})):
        assert "locked" in refused(client, token, tool, note_id=note["id"], **args)
    assert count_notes(operator) == before and stored(note["id"]).icon == ""


def test_notes28_ec2_shared_to_read_is_not_written_shared_to_write_is(client, operator, anna, as_anna):
    from .test_notes13 import share

    token = key_for(operator)
    readable = new_note(as_anna, title="Lesen", markdown="Annas Text")
    writable = new_note(as_anna, title="Schreiben", markdown="Annas Liste")
    share(as_anna, "note", readable["id"], operator, "read")
    share(as_anna, "note", writable["id"], operator, "write")
    etag = ok(client, token, "read_note", note_id=readable["id"])["etag"]
    assert "read only" in refused(client, token, "replace_note", note_id=readable["id"], etag=etag, text="x")
    assert "read only" in refused(client, token, "set_note_style", note_id=readable["id"], icon="bug")
    assert "Annas Text" in markdown_of(readable["id"])
    etag = ok(client, token, "read_note", note_id=writable["id"])["etag"]
    ok(client, token, "replace_note", note_id=writable["id"], etag=etag, text="Neue Liste")
    ok(client, token, "set_note_style", note_id=writable["id"], icon="shopping-cart")
    assert "Neue Liste" in markdown_of(writable["id"]) and stored(writable["id"]).icon == "shopping-cart"


def test_notes28_ec3_a_key_limited_to_folders_stays_inside_them(client, operator):
    inside = folder(client, "Projekt")
    outside = folder(client, "Privat")
    note = new_note(client, title="Plan", markdown="x", folder_id=inside)
    secret = new_note(client, title="Geheim", markdown="y", folder_id=outside)
    token = limited_key(operator, [inside])
    assert refused(client, token, "duplicate_note", note_id=note["id"], folder_id=outside) == "Folder not found."
    assert refused(client, token, "duplicate_note", note_id=note["id"], folder_id="inbox") == "Folder not found."
    assert refused(client, token, "set_folder_style", folder_id=outside, name="Offen") == "Folder not found."
    assert refused(client, token, "set_note_style", note_id=secret["id"], icon="bug") == "Not found."
    copy = ok(client, token, "duplicate_note", note_id=note["id"])
    assert copy["folder"]["id"] == inside
    ok(client, token, "set_folder_style", folder_id=inside, icon="star")


def test_notes28_ec4_the_limits_of_the_interface_hold(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Kurz", markdown="x")
    etag = ok(client, token, "read_note", note_id=note["id"])["etag"]
    too_long = "a" * (s.MAX_MARKDOWN + 1)
    assert "at most" in refused(client, token, "replace_note", note_id=note["id"], etag=etag, text=too_long)
    assert "at most" in refused(client, token, "set_note_style", note_id=note["id"], title="t" * (s.MAX_TITLE + 1))
    assert "at most" in refused(client, token, "duplicate_note", note_id=note["id"], title="t" * (s.MAX_TITLE + 1))
    assert markdown_of(note["id"]).strip().endswith("x")


def test_notes28_the_tools_are_in_the_list_with_their_schemas(client, operator):
    by_name = {tool.name: tool for tool in mcp.TOOLS}
    assert by_name["replace_note"].input_schema["required"] == ["note_id", "text", "etag"]
    assert "lightbulb" in by_name["set_note_style"].input_schema["properties"]["icon"]["enum"]
