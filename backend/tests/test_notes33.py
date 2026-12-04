"""NOTES-33 Verweise auf Notizen, the server's part: the address of a note as a link (EC-1, EC-2), the table of links
kept with the text, the search for a note, the state of link targets (AC-7), headings, the links to a note (AC-5,
EC-6), link texts that follow a new title or heading (AC-6) also in notes of others, locked notes (EC-3), the guest page
and the PDF (AC-8), Markdown and the ZIP (AC-9), copies (AC-10). The editor's part is tested in the page
(``frontend/src/editor/notelinks.test.tsx``)."""

from __future__ import annotations

import io
import json
import uuid
import zipfile

import pypdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import notedoc
from app.db import SessionLocal
from app.main import app
from app.models import Note, NoteUpdate, utcnow
from app.models_notelinks import NoteLink
from app.notedoc.notelinks import note_href, note_link, note_links_in
from app.notedoc.room import Access
from app.services import export, export_pdf, notelinks, notes, tags

from .conftest import make_account, new_client
from .notes_live import Live
from .test_notes3 import new_note, stored_doc, token_for
from .test_notes13_link import DE, fresh_brake_and_clock, make_link  # noqa: F401
from .test_notes20 import key_for, ok
from .test_notes24 import paired
from .test_notes32 import D, P, T, hrefs

HOST = "http://testserver"


@pytest.fixture(autouse=True)
def setup(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(notes, "LEAVE_GRACE", 0.05)
    yield
    Live.close_all()
    notelinks.settle()


@pytest.fixture
def sharing(monkeypatch: pytest.MonkeyPatch):
    """Stands in for sharing (NOTES-13): ``sharing[account_id] = {note ids}`` lets the account read those notes."""
    shared: dict[int, set[str]] = {}

    def rule(_db, account, note):
        return Access.READ if note.id in shared.get(account.id, set()) else None

    monkeypatch.setattr(notes, "ACCESS_RULES", [rule])
    monkeypatch.setattr(tags, "SHARED_NOTES", [lambda account_id: select(Note.id).where(
        Note.id.in_(sorted(shared.get(account_id, set()))))])
    return shared


@pytest.fixture
def visitor() -> TestClient:
    with TestClient(app, base_url=HOST) as browser:
        yield browser


def link(note_id: str, anchor: str | None = None, host: str = HOST) -> str:
    return f"{host}/notes/{note_id}#nexnotes-note" + (f"={anchor}" if anchor else "")


def md(text: str, note_id: str, anchor: str | None = None, host: str = HOST) -> str:
    return f"[{text}]({link(note_id, anchor, host)})"


def rows_of(note_id: str) -> set[tuple[str, str, int]]:
    with SessionLocal() as db:
        return {(row.target_id, row.anchor, row.count)
                for row in db.scalars(select(NoteLink).where(NoteLink.note_id == note_id))}


def link_runs(note_id: str) -> list[tuple[str, str]]:
    """Every linked run of text of a stored note as (text, href), the host as written."""
    out: list[tuple[str, str]] = []

    def walk(node: dict) -> None:
        for child in node.get("content") or []:
            for mark in child.get("marks") or []:
                if mark["type"] == "link":
                    out.append((child["text"], mark["attrs"]["href"]))
            walk(child)

    walk(notedoc.to_json(stored_doc(note_id)))
    return out


def touch(note_id: str, minutes: int) -> None:
    """Sets when the note was changed last, ``minutes`` after now."""
    from datetime import timedelta

    with SessionLocal() as db:
        db.get(Note, note_id).updated_at = utcnow() + timedelta(minutes=minutes)
        db.commit()


def rename(client: TestClient, note_id: str, title: str) -> None:
    answer = client.put(f"/api/notes/{note_id}/title", json={"title": title})
    assert answer.status_code == 200, answer.text
    notelinks.settle()


# --- EC-1, EC-2: the address of a note is the link -------------------------------------------------------------------

ID = "0f8fad5b-d9cb-469f-a165-70867728950e"


@pytest.mark.parametrize(("href", "wanted"), [
    (f"https://notes.example.com/notes/{ID}#nexnotes-note", (ID, None)),
    (f"http://notes.lan:8570/notes/{ID}#nexnotes-note=einführung", (ID, "einführung")),
    (f"https://other.host/notes/{ID}#nexnotes-note=ziel-1", (ID, "ziel-1")),
])
def test_notes33_ec2_a_note_link_is_known_by_marker_and_id_on_any_host(href, wanted):
    assert note_link(href) == wanted
    assert note_href(href, "11111111-2222-4333-8444-555555555555", "x").startswith(href.split("/notes/")[0])


@pytest.mark.parametrize("href", [
    f"https://notes.example.com/notes/{ID}",
    f"https://notes.example.com/notes/{ID}#nexnotes-note=",
    f"https://notes.example.com/notes/{ID.upper()}#nexnotes-note",
    f"https://notes.example.com/notes/{ID}#nexnotes-note=a b",
    f"https://notes.example.com/notes/{ID}#nexnotes-contact=abcdefghijklmnop",
    f"https://notes.example.com/x/notes/{ID}#nexnotes-note",
    f"ftp://notes.example.com/notes/{ID}#nexnotes-note",
    "#einführung",
])
def test_notes33_ec2_other_addresses_are_no_note_links(href):
    assert note_link(href) is None


def test_notes33_ec1_a_note_link_is_a_plain_link_every_way_in():
    href = link(ID, "ziel")
    cleaned = notedoc.clean_doc(D(P(T("Ziel", href))))
    assert hrefs(cleaned) == [href]
    back = notedoc.from_markdown(notedoc.to_markdown(notedoc.new_doc("", D(P(T("Ziel", href))))))
    assert hrefs(back) == [href]


def test_notes33_ec1_one_link_over_bold_counts_once_and_code_blocks_hold_none():
    href = link(ID)
    bold = {"type": "text", "text": "Not", "marks": [{"type": "bold"}, {"type": "link", "attrs": {"href": href}}]}
    document = D(P(T("Ein"), T("Ziel ", href), bold, T("iz", href)),
                 {"type": "codeBlock", "content": [{"type": "text", "text": href}]})
    assert [(found.target_id, found.anchor, found.text) for found in note_links_in(document)] == [(ID, None, "Ziel Notiz")]


# --- The table follows the text ----------------------------------------------------------------------------------


def test_notes33_ac5_the_table_follows_the_text(client, operator):
    target = new_note(client, title="Ziel", markdown="## Anfang")
    source = new_note(client, title="Quelle",
                      markdown=f"{md('Ziel', target['id'])} und {md('Ziel', target['id'])} und "
                               f"{md('Anfang', target['id'], 'anfang', 'https://elsewhere.example')}")
    assert rows_of(source["id"]) == {(target["id"], "", 2), (target["id"], "anfang", 1)}
    # The text set anew without them: the rows go.
    with SessionLocal() as db:
        note = db.get(Note, source["id"])
        note.ydoc = notedoc.new_doc("Quelle", D(P(T("nichts mehr")))).get_update()
        db.query(NoteUpdate).filter_by(note_id=source["id"]).delete()
        note.text = "nichts mehr"
        db.commit()
    assert rows_of(source["id"]) == set()


# --- AC-1: finding a note --------------------------------------------------------------------------------------------


def test_notes33_ac1_find_searches_titles_of_visible_notes_newest_first(client, operator, sharing):
    lena = make_account("lena")
    first = new_note(client, title="Äpfel kaufen")
    second = new_note(client, title="Mehr äpfel")
    new_note(client, title="Birnen")
    gone = new_note(client, title="Äpfel im Papierkorb")
    assert client.delete(f"/api/notes/{gone['id']}").status_code == 204
    with new_client(lena) as theirs:
        hers = new_note(theirs, title="Lenas Äpfel")
        hidden = new_note(theirs, title="Äpfel geheim")
    sharing[operator.id] = {hers["id"]}
    touch(first["id"], 5)
    touch(hers["id"], 3)
    found = client.get("/api/note-links/find", params={"q": "ÄPFEL"}).json()["notes"]
    assert [note["id"] for note in found] == [first["id"], hers["id"], second["id"]]
    assert hidden["id"] not in {note["id"] for note in found}
    mine = found[0]
    assert set(mine) >= {"id", "title", "icon", "color", "folder_id", "folder_name", "updated_at"}
    assert mine["folder_inbox"] is True and mine["title"] == "Äpfel kaufen"
    # Somebody else's folder is not named.
    assert found[1]["folder_name"] == "" and found[1]["folder_inbox"] is False
    # Empty: every note, the limit holds.
    every = client.get("/api/note-links/find", params={"limit": 2}).json()["notes"]
    assert len(every) == 2
    assert len(client.get("/api/note-links/find", params={"limit": 500}).json()["notes"]) == 4


def test_notes33_ec3_find_leaves_out_locked_notes(client, operator):
    shown = new_note(client, title="Tresor offen")
    locked = new_note(client, title="Tresor zu")
    with SessionLocal() as db:
        db.get(Note, locked["id"]).locked = True
        db.commit()
    found = client.get("/api/note-links/find", params={"q": "tresor"}).json()["notes"]
    assert [note["id"] for note in found] == [shown["id"]]


# --- AC-7: what became of a target -------------------------------------------------------------------------------


def test_notes33_ac7_targets_say_ok_trash_gone_and_hidden_without_a_title(client, operator):
    lena = make_account("lena")
    fine = new_note(client, title="Da")
    assert client.put(f"/api/notes/{fine['id']}/icon", json={"icon": "star"}).status_code == 200
    trashed = new_note(client, title="Weg")
    assert client.delete(f"/api/notes/{trashed['id']}").status_code == 204
    locked = new_note(client, title="Tresor")
    with SessionLocal() as db:
        db.get(Note, locked["id"]).locked = True
        db.commit()
    with new_client(lena) as theirs:
        secret = new_note(theirs, title="Geheimer Titel")
    missing = "11111111-2222-4333-8444-555555555555"
    ids = ",".join([fine["id"], trashed["id"], locked["id"], secret["id"], missing])
    found = client.get("/api/note-links/targets", params={"ids": ids}).json()["targets"]
    assert found[fine["id"]] == {"state": "ok", "title": "Da", "icon": "star", "color": "", "locked": False}
    assert found[trashed["id"]] == {"state": "trash", "title": "Weg"}
    assert found[locked["id"]] == {"state": "ok", "title": "Tresor", "icon": "", "color": "", "locked": True}
    assert found[secret["id"]] == {"state": "hidden"}
    assert found[missing] == {"state": "gone"}
    assert "Geheimer" not in json.dumps(found)
    too_many = ",".join([missing] * 201)
    assert client.get("/api/note-links/targets", params={"ids": too_many}).status_code == 422


def test_notes33_ac7_a_shared_note_is_a_target_again_at_once(client, operator, sharing):
    lena = make_account("lena")
    with new_client(lena) as theirs:
        hers = new_note(theirs, title="Lenas Plan")
    ask = {"ids": hers["id"]}
    assert client.get("/api/note-links/targets", params=ask).json()["targets"][hers["id"]] == {"state": "hidden"}
    sharing[operator.id] = {hers["id"]}
    assert client.get("/api/note-links/targets", params=ask).json()["targets"][hers["id"]]["state"] == "ok"


# --- Headings --------------------------------------------------------------------------------------------------------


def test_notes33_ac1_headings_of_a_note_with_their_anchors(client, operator):
    lena = make_account("lena")
    note = new_note(client, title="Handbuch", markdown="# Ziel\n\ntext\n\n## Ziel\n\n### !!!\n\n### Ende")
    found = client.get(f"/api/notes/{note['id']}/headings").json()["headings"]
    assert found == [{"level": 1, "text": "Ziel", "anchor": "ziel"}, {"level": 2, "text": "Ziel", "anchor": "ziel-1"},
                     {"level": 3, "text": "Ende", "anchor": "ende"}]
    with new_client(lena) as theirs:
        assert theirs.get(f"/api/notes/{note['id']}/headings").status_code == 404
    locked = new_note(client, title="Tresor", markdown="## Geheim")
    with SessionLocal() as db:
        db.get(Note, locked["id"]).locked = True
        db.commit()
    assert client.get(f"/api/notes/{locked['id']}/headings").status_code == 404
    assert client.delete(f"/api/notes/{note['id']}").status_code == 204
    assert client.get(f"/api/notes/{note['id']}/headings").status_code == 404


# --- AC-5, EC-6: the links to a note -------------------------------------------------------------------------------


def test_notes33_ac5_backlinks_are_the_visible_notes_linking_here_newest_first(client, operator, sharing):
    lena = make_account("lena")
    # A link of the note to itself is no link to it from elsewhere (EC-4).
    target_id = str(uuid.uuid4())
    target = new_note(client, id=target_id, title="Ziel", markdown=md("Anfang", target_id))
    assert rows_of(target_id) == {(target_id, "", 1)}
    older = new_note(client, title="Älter", markdown=md("Ziel", target["id"]))
    newer = new_note(client, title="Neuer", markdown=md("Abschnitt", target["id"], "abschnitt", "http://other:1"))
    new_note(client, title="Ohne", markdown="[woanders](https://example.com)")
    trashed = new_note(client, title="Papierkorb", markdown=md("Ziel", target["id"]))
    assert client.delete(f"/api/notes/{trashed['id']}").status_code == 204
    with new_client(lena) as theirs:
        shared = new_note(theirs, title="Geteilt", markdown=md("Ziel", target["id"]))
        hidden = new_note(theirs, title="Nicht geteilt", markdown=md("Ziel", target["id"]))
    sharing[operator.id] = {shared["id"]}
    touch(older["id"], 1)
    touch(newer["id"], 9)
    touch(shared["id"], 5)
    answer = client.get(f"/api/notes/{target['id']}/backlinks")
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert [note["id"] for note in found["notes"]] == [newer["id"], shared["id"], older["id"]]
    assert found["more"] == 0
    assert set(found["notes"][0]) == {"id", "title", "icon", "color", "folder_id", "updated_at"}
    assert hidden["id"] not in json.dumps(found) and "Nicht geteilt" not in json.dumps(found)


def test_notes33_ac5_backlinks_of_a_note_one_may_not_see_are_not_there(client, operator):
    lena = make_account("lena")
    with new_client(lena) as theirs:
        hers = new_note(theirs, title="Lenas")
    assert client.get(f"/api/notes/{hers['id']}/backlinks").status_code == 404
    assert client.get("/api/notes/no-such-note/backlinks").status_code == 404


def test_notes33_ec6_at_most_fifty_backlinks_and_how_many_more(client, operator):
    target = new_note(client, title="Beliebt")
    with SessionLocal() as db:
        account = db.get(type(operator), operator.id)
        for number in range(53):
            notes.create(db, account, title=f"Quelle {number}", markdown=md("Beliebt", target["id"]))
    found = client.get(f"/api/notes/{target['id']}/backlinks").json()
    assert len(found["notes"]) == 50 and found["more"] == 3


APP_ID = "Qm9Wb21pUGhvbmVfMDAwMD"


def test_notes33_ec2_a_note_made_in_the_iphone_app_is_linked_found_and_followed(client, operator):
    """The iPhone app makes its notes with 22 characters of base64url as their id, kept on the server too: a link to
    such a note counts, is listed under the links to it and follows its new title like any other."""
    assert note_link(link(APP_ID, "plan")) == (APP_ID, "plan")
    assert note_link(link("a" * 16)) == ("a" * 16, None) and note_link(link("a" * 33)) is None
    assert note_link(link("abc def ghij klmnop")) is None
    with SessionLocal() as db:
        account = db.get(type(operator), operator.id)
        notes.create_from_device(db, account, note_id=APP_ID, folder_id=None, paper=None, icon=None)
        db.commit()
    rename(client, APP_ID, "Vom iPhone")
    source = new_note(client, title="Quelle", markdown=f"{md('Vom iPhone', APP_ID)} {md('Vom iPhone › Plan', APP_ID, 'plan')}")
    assert rows_of(source["id"]) == {(APP_ID, "", 1), (APP_ID, "plan", 1)}
    found = client.get(f"/api/notes/{APP_ID}/backlinks").json()
    assert [note["id"] for note in found["notes"]] == [source["id"]]
    assert client.get("/api/note-links/targets", params={"ids": APP_ID}).json()["targets"][APP_ID]["state"] == "ok"
    rename(client, APP_ID, "Vom Telefon")
    assert link_runs(source["id"]) == [("Vom Telefon", link(APP_ID)), ("Vom Telefon › Plan", link(APP_ID, "plan"))]


# --- AC-6: link texts follow -------------------------------------------------------------------------------------


def test_notes33_ac6_a_new_title_follows_into_link_texts_own_text_stays(client, operator):
    target = new_note(client, title="Projekt", markdown="## Plan")
    source = new_note(client, title="Quelle",
                      markdown=f"{md('Projekt', target['id'])}, {md('Projekt › Plan', target['id'], 'plan')}, "
                               f"{md('mein Text', target['id'])}, {md('Projekt', ID, host='https://x.example')}")
    rename(client, target["id"], "Vorhaben")
    assert link_runs(source["id"]) == [
        ("Vorhaben", link(target["id"])), ("Vorhaben › Plan", link(target["id"], "plan")),
        ("mein Text", link(target["id"])), ("Projekt", link(ID, host="https://x.example"))]
    # The server's own change: nobody is named for it, so no history author and no notification (NOTES-14).
    with SessionLocal() as db:
        authors = set(db.scalars(select(NoteUpdate.account_id).where(NoteUpdate.note_id == source["id"])))
    assert authors == {None}


def test_notes33_ac6_notes_of_others_follow_too(client, operator, sharing):
    lena = make_account("lena")
    target = new_note(client, title="Rezept")
    sharing[lena.id] = {target["id"]}
    with new_client(lena) as theirs:
        hers = new_note(theirs, title="Lenas Liste", markdown=f"Siehe {md('Rezept', target['id'])}")
    # The renamer may neither read nor write Lena's note.
    assert client.get(f"/api/notes/{hers['id']}").status_code == 404
    rename(client, target["id"], "Omas Rezept")
    assert link_runs(hers["id"]) == [("Omas Rezept", link(target["id"]))]


def test_notes33_ac6_an_open_editor_sees_the_new_link_text_at_once(client, operator):
    target = new_note(client, title="Alt")
    source = new_note(client, title="Quelle", markdown=f"Zu {md('Alt', target['id'])}")
    live = Live(client, source["id"], token_for(operator))
    assert live.pump(lambda: live.synced)
    rename(client, target["id"], "Neu")
    assert live.pump(lambda: live.text == "Zu Neu"), live.text
    live.close()


def test_notes33_ac6_a_title_typed_away_leaves_the_links(client, operator):
    target = new_note(client, title="Bleibt")
    source = new_note(client, title="Quelle", markdown=md("Bleibt", target["id"]))
    rename(client, target["id"], "")
    assert link_runs(source["id"]) == [("Bleibt", link(target["id"]))]


def test_notes33_ac6_links_follow_a_moved_heading_from_other_notes(client, operator, sharing):
    lena = make_account("lena")
    target = new_note(client, title="Handbuch", markdown="## Einleitung\n\n## Ende")
    source = new_note(client, title="Quelle",
                      markdown=f"{md('Handbuch › Einleitung', target['id'], 'einleitung', 'http://lan:8570')} "
                               f"{md('Anfang', target['id'], 'einleitung')} {md('Handbuch › Ende', target['id'], 'ende')}")
    sharing[lena.id] = {target["id"]}
    with new_client(lena) as theirs:
        hers = new_note(theirs, title="Lenas", markdown=md("Handbuch › Einleitung", target["id"], "einleitung"))
    moves = [{"from": "einleitung", "to": "überblick", "old_text": "Einleitung", "new_text": "Überblick"},
             {"from": "ende", "to": "ende", "old_text": "Ende", "new_text": "Ende"}]
    answer = client.post(f"/api/notes/{target['id']}/anchors-moved", json={"moves": moves})
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"changed": 2}
    assert link_runs(source["id"]) == [
        ("Handbuch › Überblick", link(target["id"], "überblick", "http://lan:8570")),
        ("Anfang", link(target["id"], "überblick")), ("Handbuch › Ende", link(target["id"], "ende"))]
    assert link_runs(hers["id"]) == [("Handbuch › Überblick", link(target["id"], "überblick"))]
    # Only who may write the note says its headings moved.
    with new_client(lena) as theirs:
        assert theirs.post(f"/api/notes/{target['id']}/anchors-moved", json={"moves": moves}).status_code == 404


def test_notes33_ac6_the_iphone_app_says_headings_moved_and_links_follow(client, operator, sharing):
    """NOTESIOS-33: the app renamed a heading in its editor and says so over ``/api/app/1``; links from other notes
    follow as after a rename in the browser. Only a device of who may write the note may say it."""
    lena = make_account("lena")
    app_ = paired(client)
    assert "anchors_moved" in app_.get("/hello").json()["features"]
    target = new_note(client, title="Handbuch", markdown="## Einleitung")
    source = new_note(client, title="Quelle", markdown=f"{md('Handbuch › Einleitung', target['id'], 'einleitung')} "
                                                       f"{md('Anfang', target['id'], 'einleitung')}")
    moves = [{"from": "einleitung", "to": "überblick", "old_text": "Einleitung", "new_text": "Überblick"}]
    answer = app_.post(f"/notes/{target['id']}/anchors-moved", {"moves": moves})
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"changed": 1}
    assert link_runs(source["id"]) == [("Handbuch › Überblick", link(target["id"], "überblick")),
                                       ("Anfang", link(target["id"], "überblick"))]
    # A device without the key, and the device of somebody who may only read the note, may not.
    assert client.post(f"/api/app/1/notes/{target['id']}/anchors-moved", json={"moves": moves}).status_code == 401
    sharing[lena.id] = {target["id"]}
    with new_client(lena) as theirs:
        hers = paired(theirs, "Lenas iPhone")
        refused = hers.post(f"/notes/{target['id']}/anchors-moved", {"moves": moves})
    assert refused.status_code == 404, refused.text
    assert link_runs(source["id"])[0] == ("Handbuch › Überblick", link(target["id"], "überblick"))


# --- EC-3: locked notes -----------------------------------------------------------------------------------------


def test_notes33_ec3_links_from_a_locked_note_count_nowhere_and_stay(client, operator):
    target = new_note(client, title="Ziel")
    source = new_note(client, title="Tresor", markdown=md("Ziel", target["id"]))
    assert rows_of(source["id"]) == {(target["id"], "", 1)}
    with SessionLocal() as db:
        note = db.get(Note, source["id"])
        note.locked = True
        note.text = ""
        db.commit()
    assert rows_of(source["id"]) == set()
    assert client.get(f"/api/notes/{target['id']}/backlinks").json() == {"notes": [], "more": 0}
    with SessionLocal() as db:
        before = db.scalar(select(func.count()).select_from(NoteUpdate).where(NoteUpdate.note_id == source["id"]))
    rename(client, target["id"], "Neues Ziel")
    with SessionLocal() as db:
        after = db.scalar(select(func.count()).select_from(NoteUpdate).where(NoteUpdate.note_id == source["id"]))
    assert after == before


# --- AC-8: guest page and PDF --------------------------------------------------------------------------------------


def test_notes33_ac8_on_the_guest_page_a_note_link_is_only_text(client, operator, visitor):
    target = new_note(client, title="Privat")
    note = new_note(client, title="Geteilt", markdown=f"Siehe {md('Privat', target['id'])} und [Web](https://example.com)")
    page = visitor.get(make_link(client, note["id"])["path"], headers=DE)
    assert page.status_code == 200
    assert "Siehe Privat und" in page.text and target["id"] not in page.text
    assert 'href="https://example.com"' in page.text


def test_notes33_ac8_in_the_pdf_a_note_link_is_only_text(client, operator, visitor, monkeypatch):
    monkeypatch.setattr(export_pdf, "INLINE", True)
    target = new_note(client, title="Privat")
    note = new_note(client, title="Geteilt", markdown=f"Siehe {md('Privat', target['id'])} und [Web](https://example.com)")
    pdf = visitor.get(f"{make_link(client, note['id'])['path']}/pdf", headers=DE)
    assert pdf.status_code == 200, pdf.text
    uris = []
    reader = pypdf.PdfReader(io.BytesIO(pdf.content))
    for page in reader.pages:
        for annot in page.get("/Annots") or []:
            action = annot.get_object().get("/A")
            if action is not None and action.get_object().get("/URI"):
                uris.append(str(action.get_object()["/URI"]))
    assert uris == ["https://example.com"]
    assert "Privat" in "".join(page.extract_text() for page in reader.pages)


# --- AC-9: Markdown and the ZIP --------------------------------------------------------------------------------------


def test_notes33_ac9_one_note_and_mcp_keep_the_address_and_read_it_back(client, operator):
    target = new_note(client, title="Ziel")
    href = link(target["id"], "teil")
    note = new_note(client, title="Quelle", markdown=f"[Ziel › Teil]({href})")
    single = client.get(f"/api/export/notes/{note['id']}/markdown")
    assert single.status_code == 200 and f"[Ziel › Teil]({href})" in single.text
    token = key_for(operator)
    read = ok(client, token, "read_note", note_id=note["id"])
    assert href in json.dumps(read, ensure_ascii=False)
    ok(client, token, "replace_note", note_id=note["id"], etag=read["etag"], text=f"[Anders]({link(target['id'])})")
    assert link_runs(note["id"]) == [("Anders", link(target["id"]))]
    assert rows_of(note["id"]) == {(target["id"], "", 1)}


def test_notes33_ac9_in_a_zip_links_to_notes_inside_are_relative_outside_keep_the_address(client, operator,
                                                                                          monkeypatch):
    monkeypatch.setattr(export, "AUTO", False)
    monkeypatch.setattr(export, "total_bytes", lambda: 4 * 1024**3)
    top = client.post("/api/folders", json={"name": "Projekte"}).json()["id"]
    sub = client.post("/api/folders", json={"name": "Alte Sachen", "parent_id": top}).json()["id"]
    target = new_note(client, title="Mein Plan", folder_id=top)
    outside = new_note(client, title="Draußen")
    source = new_note(client, title="Quelle", folder_id=sub,
                      markdown=f"{md('Plan', target['id'], 'schritt-2')} {md('Draußen', outside['id'])}")
    beside = new_note(client, title="Daneben", folder_id=top, markdown=md("Quelle", source["id"]))
    answer = client.post("/api/export/jobs", json={"folder_id": top})
    assert answer.status_code == 202, answer.text
    export.run_pending()
    job = client.get("/api/export/jobs").json()[0]
    archive = zipfile.ZipFile(io.BytesIO(client.get(f"/api/export/jobs/{job['id']}/download").content))
    text = archive.read("Projekte/Alte Sachen/Quelle.md").decode()
    assert "[Plan](../Mein%20Plan.md#schritt-2)" in text
    assert f"[Draußen]({link(outside['id'])})" in text
    assert "[Quelle](Alte%20Sachen/Quelle.md)" in archive.read("Projekte/Daneben.md").decode()
    assert beside["id"]


# --- AC-10: copies -----------------------------------------------------------------------------------------------


def test_notes33_ac10_a_copied_folder_links_its_own_copies_and_keeps_links_elsewhere(client, operator):
    top = client.post("/api/folders", json={"name": "Reise"}).json()["id"]
    outside = new_note(client, title="Draußen")
    target = new_note(client, title="Packliste", folder_id=top, markdown="## Kleidung")
    source = new_note(client, title="Plan", folder_id=top,
                      markdown=f"{md('Packliste › Kleidung', target['id'], 'kleidung', 'http://lan:8570')} "
                               f"{md('Draußen', outside['id'])}")
    answer = client.post(f"/api/folders/{top}/duplicate", json={"name": "Reise 2", "notes": True})
    assert answer.status_code in (200, 201), answer.text
    copy = answer.json()["folder"]["id"]
    with SessionLocal() as db:
        copies = {row.title: row.id for row in db.scalars(select(Note).where(Note.folder_id == copy))}
    assert link_runs(copies["Plan"]) == [
        ("Packliste › Kleidung", link(copies["Packliste"], "kleidung", "http://lan:8570")),
        ("Draußen", link(outside["id"]))]
    assert rows_of(copies["Plan"]) == {(copies["Packliste"], "kleidung", 1), (outside["id"], "", 1)}
    # The original stays as it was.
    assert link_runs(source["id"])[0][1] == link(target["id"], "kleidung", "http://lan:8570")


def test_notes33_ac10_a_copied_note_links_the_originals(client, operator):
    target = new_note(client, title="Ziel")
    source = new_note(client, title="Quelle", markdown=md("Ziel", target["id"]))
    answer = client.post(f"/api/notes/{source['id']}/duplicate")
    assert answer.status_code == 201, answer.text
    assert link_runs(answer.json()["id"]) == [("Ziel", link(target["id"]))]
    assert rows_of(answer.json()["id"]) == {(target["id"], "", 1)}
