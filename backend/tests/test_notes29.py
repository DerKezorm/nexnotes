"""NOTES-29 Ordnerstruktur kopieren: a folder with every folder below it as a new folder beside it
(``POST /api/folders/{id}/duplicate``, the same under ``/api/app/1``), on request with its notes, whose attachments
become the copy's own."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Account, Folder, Note
from app.models_attachments import Attachment
from app.models_shares import Share
from app.notedoc import doc as notedoc
from app.services import attachments, folder_copy, history, notes, trash

from .conftest import make_account, new_client
from .notes_live import Live
from .test_notes3 import new_note, stored, stored_doc
from .test_notes10 import add_blocks, attached, block, png_with_text, row_of
from .test_notes20 import markdown_of


@pytest.fixture(autouse=True)
def setup(client, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(notes, "LEAVE_GRACE", 0.05)
    attachments.register()
    history.register()
    trash.register()
    yield
    Live.close_all()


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


def duplicate(client: TestClient, folder_id: str, name: str, with_notes: bool | None = None):
    body: dict = {"name": name}
    if with_notes is not None:
        body["notes"] = with_notes
    return client.post(f"/api/folders/{folder_id}/duplicate", json=body)


def tree(client: TestClient) -> dict[str, dict]:
    return {entry["id"]: entry for entry in client.get("/api/folders").json()["folders"]}


def branch_of(client: TestClient, top: str) -> list[tuple[int, str, str, str]]:
    """The branch below ``top`` as (depth, name, icon, colour), in sidebar order."""
    found = tree(client)
    out: list[tuple[int, str, str, str]] = []

    def walk(parent: str, depth: int) -> None:
        for entry in found.values():
            if entry["parent_id"] == parent:
                out.append((depth, entry["name"], entry["icon"], entry["color"]))
                walk(entry["id"], depth + 1)

    walk(top, 1)
    return sorted(out)


def app_branch(client: TestClient) -> dict[str, str]:
    """App 1 with Fehler (bug, red) and Ideen (lightbulb, honey), Ideen with Später; one note in each but Später."""
    root = folder(client, "Bestehende Apps")
    app = folder(client, "App 1", root, icon="code", color="blue")
    bugs = folder(client, "Fehler", app, icon="bug", color="red")
    ideas = folder(client, "Ideen", app, icon="lightbulb", color="honey")
    later = folder(client, "Später", ideas)
    return {"root": root, "app": app, "bugs": bugs, "ideas": ideas, "later": later}


def notes_in(folder_id: str) -> list[Note]:
    with SessionLocal() as db:
        rows = db.scalars(select(Note).where(Note.folder_id == folder_id, Note.deleted_at.is_(None))
                          .order_by(Note.title)).all()
        for row in rows:
            db.expunge(row)
        return list(rows)


def count(model) -> int:
    with SessionLocal() as db:
        return int(db.scalar(select(func.count()).select_from(model)) or 0)


# --- AC-1, AC-2: the branch, beside the original, without notes ----------------------------------------------------


def test_notes29_ac1_the_branch_is_copied_with_names_symbols_and_colors_beside_the_original(client, operator):
    made = app_branch(client)
    answer = duplicate(client, made["app"], "App 2")
    assert answer.status_code == 201, answer.text
    done = answer.json()
    copy = done["folder"]
    assert copy["name"] == "App 2" and copy["parent_id"] == made["root"]
    assert (copy["icon"], copy["color"]) == ("code", "blue")
    assert done["folders"] == 4 and done["notes"] == 0 and done["left_locked"] == 0
    assert branch_of(client, copy["id"]) == branch_of(client, made["app"]) == [
        (1, "Fehler", "bug", "red"), (1, "Ideen", "lightbulb", "honey"), (2, "Später", "folder", "")]
    # The original is as it was.
    assert tree(client)[made["app"]]["name"] == "App 1"


def test_notes29_ac2_without_the_tick_no_note_comes_along(client, operator):
    made = app_branch(client)
    new_note(client, title="Absturz", markdown="x", folder_id=made["bugs"])
    before = count(Note)
    done = duplicate(client, made["app"], "App 2").json()
    assert done["notes"] == 0 and count(Note) == before
    assert all(entry["count"] == 0 for entry in tree(client).values()
               if entry["parent_id"] == done["folder"]["id"])


# --- AC-3, AC-4: with the notes ------------------------------------------------------------------------------------


def test_notes29_ac3_with_the_tick_the_notes_come_along_into_their_folders(client, operator):
    made = app_branch(client)
    bug = new_note(client, title="Absturz", markdown="Beim Start #fehler", folder_id=made["bugs"])
    new_note(client, title="Kopierknopf", markdown="- [ ] Haken", folder_id=made["ideas"])
    with SessionLocal() as db:
        row = db.get(Note, bug["id"])
        row.icon, row.color, row.paper = "bug", "red", "grid"
        db.commit()
    done = duplicate(client, made["app"], "App 2", with_notes=True).json()
    assert done["notes"] == 2
    copies = {entry["name"]: entry["id"] for entry in tree(client).values()
              if entry["parent_id"] == done["folder"]["id"]}
    [bug_copy] = notes_in(copies["Fehler"])
    [idea_copy] = notes_in(copies["Ideen"])
    assert bug_copy.id != bug["id"] and bug_copy.title == "Absturz" and bug_copy.owner_id == operator.id
    assert (bug_copy.icon, bug_copy.color, bug_copy.paper) == ("bug", "red", "grid")
    assert "Beim Start" in markdown_of(bug_copy.id) and "Haken" in markdown_of(idea_copy.id)
    # The originals stay where they are.
    assert [note.id for note in notes_in(made["bugs"])] == [bug["id"]]
    # The copy is found by its words and tags like any other note.
    found = client.get("/api/search", params={"q": "#fehler"}).json()
    assert {item["id"] for item in found["items"]} >= {bug["id"], bug_copy.id}


def test_notes29_ac4_a_copied_note_is_a_new_note_with_its_own_history(client, operator):
    made = app_branch(client)
    note = new_note(client, title="Absturz", markdown="erste Fassung", folder_id=made["bugs"])
    old = stored(note["id"])
    history.take_now(note["id"], force=True)
    done = duplicate(client, made["app"], "App 2", with_notes=True).json()
    copies = {entry["name"]: entry["id"] for entry in tree(client).values()
              if entry["parent_id"] == done["folder"]["id"]}
    [copy] = notes_in(copies["Fehler"])
    assert copy.created_at >= old.created_at
    assert client.get(f"/api/notes/{copy.id}/history").json()["versions"] == []


# --- AC-5: attachments are the copy's own ----------------------------------------------------------------------------


def test_notes29_ac5_attachments_are_copied_and_deleting_either_side_leaves_the_other(client, operator):
    made = app_branch(client)
    note = new_note(client, title="Bildschirm", markdown="Siehe Bild", folder_id=made["bugs"])
    picture = attached(client, note["id"], png_with_text(), "shot.png")
    add_blocks(note["id"], operator.id, block("image", picture))
    done = duplicate(client, made["app"], "App 2", with_notes=True).json()
    assert done["notes"] == 1
    copies = {entry["name"]: entry["id"] for entry in tree(client).values()
              if entry["parent_id"] == done["folder"]["id"]}
    [copy] = notes_in(copies["Fehler"])
    with SessionLocal() as db:
        own = db.scalars(select(Attachment).where(Attachment.note_id == copy.id)).all()
        assert len(own) == 1
        copied_id = own[0].id
    assert copied_id != picture["id"]
    assert attachments.path_of(copied_id).read_bytes() == attachments.path_of(picture["id"]).read_bytes()
    # The copy's block names its own attachment, the original's still its own.
    assert notedoc.attachment_refs(notedoc.to_json(stored_doc(copy.id))) == [copied_id]
    assert notedoc.attachment_refs(notedoc.to_json(stored_doc(note["id"]))) == [picture["id"]]
    assert client.get(f"/api/attachments/{copied_id}/file").status_code == 200
    # Deleting the copy for good leaves the original's file.
    assert client.delete(f"/api/notes/{copy.id}").status_code in (200, 204)
    assert client.delete(f"/api/trash/notes/{copy.id}").status_code == 200
    assert row_of(copied_id) is None and not attachments.path_of(copied_id).exists()
    assert row_of(picture["id"]) is not None and attachments.path_of(picture["id"]).exists()
    assert client.get(f"/api/attachments/{picture['id']}/file").status_code == 200


def test_notes29_ac5_deleting_the_original_for_good_leaves_the_copys_files(client, operator):
    made = app_branch(client)
    note = new_note(client, title="Bildschirm", markdown="Siehe Bild", folder_id=made["bugs"])
    picture = attached(client, note["id"], png_with_text(), "shot.png")
    add_blocks(note["id"], operator.id, block("image", picture))
    done = duplicate(client, made["app"], "App 2", with_notes=True).json()
    copies = {entry["name"]: entry["id"] for entry in tree(client).values()
              if entry["parent_id"] == done["folder"]["id"]}
    [copy] = notes_in(copies["Fehler"])
    with SessionLocal() as db:
        copied_id = db.scalars(select(Attachment.id).where(Attachment.note_id == copy.id)).one()
    assert client.delete(f"/api/notes/{note['id']}").status_code in (200, 204)
    assert client.delete(f"/api/trash/notes/{note['id']}").status_code == 200
    assert row_of(picture["id"]) is None
    assert row_of(copied_id) is not None and attachments.path_of(copied_id).exists()
    assert client.get(f"/api/attachments/{copied_id}/file").status_code == 200


# --- AC-6, AC-7: whose the copy is ----------------------------------------------------------------------------------


def test_notes29_ac6_a_folder_shared_with_me_is_copied_to_my_top_and_is_mine(client, operator, anna, as_anna):
    from .test_notes13 import share

    kitchen = folder(as_anna, "Küche")
    hers = folder(as_anna, "Rezepte", kitchen, icon="utensils")
    inner = folder(as_anna, "Kuchen", hers)
    new_note(as_anna, title="Apfelkuchen", markdown="Äpfel", folder_id=inner)
    share(as_anna, "folder", hers, operator, "read")
    done = duplicate(client, hers, "Meine Rezepte", with_notes=True)
    assert done.status_code == 201, done.text
    copy = done.json()["folder"]
    assert copy["parent_id"] is None and copy["icon"] == "utensils"
    with SessionLocal() as db:
        made = db.get(Folder, copy["id"])
        assert made.owner_id == operator.id
        children = db.scalars(select(Folder).where(Folder.parent_id == copy["id"])).all()
        assert [(child.name, child.owner_id) for child in children] == [("Kuchen", operator.id)]
        [cake] = db.scalars(select(Note).where(Note.folder_id == children[0].id)).all()
        assert cake.owner_id == operator.id and cake.title == "Apfelkuchen"
    # Her tree is as it was.
    assert {entry["name"] for entry in tree(as_anna).values()} == {"Küche", "Rezepte", "Kuchen"}


def test_notes29_ac7_shares_do_not_come_along(client, operator, anna, as_anna):
    from .test_notes13 import share

    made = app_branch(client)
    note = new_note(client, title="Absturz", markdown="x", folder_id=made["bugs"])
    share(client, "folder", made["app"], anna, "write")
    share(client, "note", note["id"], anna, "read")
    before = count(Share)
    done = duplicate(client, made["app"], "App 2", with_notes=True).json()
    assert count(Share) == before
    seen = {item["id"] for group in as_anna.get("/api/shares/with-me").json()["groups"] for item in group["items"]}
    assert done["folder"]["id"] not in seen and made["app"] in seen


# --- AC-8: the app's way ---------------------------------------------------------------------------------------------


def test_notes29_ac8_the_app_copies_the_same_way(client, operator):
    from .test_notes24 import paired

    made = app_branch(client)
    new_note(client, title="Absturz", markdown="x", folder_id=made["bugs"])
    app = paired(client)
    assert "folder_copy" in app.get("/hello").json()["features"]
    answer = app.post(f"/folders/{made['app']}/duplicate", {"name": "App 3", "notes": True})
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["folder"]["name"] == "App 3" and body["folders"] == 4 and body["notes"] == 1
    assert app.post("/folders/inbox/duplicate", {"name": "Post"}).status_code == 400


# --- Edge cases -------------------------------------------------------------------------------------------------------


def test_notes29_ec1_a_taken_or_empty_name_is_refused_and_nothing_is_made(client, operator):
    made = app_branch(client)
    folder(client, "App 2", made["root"])
    before = count(Folder)
    taken = duplicate(client, made["app"], "app 2")
    assert taken.status_code == 409 and taken.json()["detail"]["code"] == "folder_name_taken"
    empty = duplicate(client, made["app"], "   ")
    assert empty.status_code == 400 and empty.json()["detail"]["code"] == "folder_name_missing"
    long = duplicate(client, made["app"], "x" * 61)
    assert long.json()["detail"]["code"] == "folder_name_too_long"
    assert count(Folder) == before


def test_notes29_ec2_the_inbox_and_a_folder_one_may_not_see_are_refused(client, operator, anna, as_anna):
    inbox = client.get("/api/folders").json()["inbox"]["id"]
    assert duplicate(client, inbox, "Post").json()["detail"]["code"] == "inbox_fixed"
    hers = folder(as_anna, "Privat")
    answer = duplicate(client, hers, "Meins")
    assert answer.status_code == 404
    assert duplicate(client, "no-such-folder", "x").status_code == 404


def test_notes29_ec3_locked_notes_stay_behind_and_are_counted(client, operator):
    made = app_branch(client)
    new_note(client, title="Offen", markdown="x", folder_id=made["bugs"])
    locked = new_note(client, title="Tresor", markdown="PIN", folder_id=made["bugs"])
    with SessionLocal() as db:
        db.get(Note, locked["id"]).locked = True
        db.commit()
    done = duplicate(client, made["app"], "App 2", with_notes=True).json()
    assert done["notes"] == 1 and done["left_locked"] == 1
    copies = {entry["name"]: entry["id"] for entry in tree(client).values()
              if entry["parent_id"] == done["folder"]["id"]}
    assert [note.title for note in notes_in(copies["Fehler"])] == ["Offen"]


def test_notes29_ec4_a_copy_that_does_not_fit_the_storage_makes_nothing(client, operator):
    made = app_branch(client)
    note = new_note(client, title="Bildschirm", markdown="Bild", folder_id=made["bugs"])
    picture = attached(client, note["id"], png_with_text(), "shot.png")
    add_blocks(note["id"], operator.id, block("image", picture))
    with SessionLocal() as db:
        db.get(Account, operator.id).storage_limit = attachments.used(db, operator.id) + 10
        db.commit()
    folders_before, notes_before, files_before = count(Folder), count(Note), count(Attachment)
    answer = duplicate(client, made["app"], "App 2", with_notes=True)
    assert answer.status_code == 507 and answer.json()["detail"]["code"] == "storage_limit_reached"
    assert (count(Folder), count(Note), count(Attachment)) == (folders_before, notes_before, files_before)
    # Without the notes it fits.
    assert duplicate(client, made["app"], "App 2").status_code == 201


def test_notes29_ec5_a_failure_while_writing_leaves_nothing_behind(client, operator, monkeypatch):
    made = app_branch(client)
    note = new_note(client, title="Bildschirm", markdown="Bild", folder_id=made["bugs"])
    picture = attached(client, note["id"], png_with_text(), "shot.png")
    add_blocks(note["id"], operator.id, block("image", picture))
    files_before = set(attachments.root().iterdir())
    folders_before, notes_before = count(Folder), count(Note)

    def broken(_db, _note):
        raise RuntimeError("disk gone")

    monkeypatch.setattr(notes, "_written", broken)
    with pytest.raises(RuntimeError):
        duplicate(client, made["app"], "App 2", with_notes=True)
    assert (count(Folder), count(Note)) == (folders_before, notes_before)
    assert set(attachments.root().iterdir()) == files_before


def test_notes29_ec6_too_many_folders_are_refused_with_the_limit(client, operator, monkeypatch):
    made = app_branch(client)
    monkeypatch.setattr(folder_copy, "MAX_FOLDERS", 3)
    answer = duplicate(client, made["app"], "App 2")
    assert answer.status_code == 422 and answer.json()["detail"]["code"] == "folder_copy_too_large"
    assert answer.json()["detail"]["maximum"] == 3
