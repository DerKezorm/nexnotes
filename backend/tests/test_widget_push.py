"""The widgets of the app (NOTESIOS-24 at the server): what ``GET /api/app/1/widget`` gives them, and that they hear of a
change of what they show, whichever way it came, once and gathered, and of nothing else (``services/widget_push.py``).
How a push is gathered, sent and given up is the module's (``tests/nexgeraete/test_nexgeraete_widgets.py``)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select

from app.db import SessionLocal, engine
from app.models import Account, Note
from app.models_app import WidgetNote, WidgetPush
from app.models_shares import Share
from app.notedoc import edit
from app.services import apppush, appsync, geraete_store, notes, trash, widget_push
from app.services.geraete_config import clock
from app.services.widget_push import WIDGETS, first_words, picture

from .conftest import make_account, new_client
from .notes_live import Live
from .test_notes3 import token_for, wait_for
from .test_notes13 import make_folder, share, unshare
from .test_notes16 import VAULT_PASSWORD
from .test_notes24 import NOTE_A, App, paired
from .vault_client import Device as VaultDevice

#: Long enough for the next push to the same account.
NEXT = WIDGETS.gap + WIDGETS.quiet
#: A checklist of the iPhone app is asked for by its note.
LIST = "- [ ] Milk\n- [x] Bread\n- [ ] Eggs"


class Relay:
    """What went out to widgets."""

    def __init__(self) -> None:
        self.posts: list[dict[str, Any]] = []
        self.now = 1000.0

    def send(self, url: str, body: dict[str, Any]) -> int:
        if body.get("widget"):
            assert url.endswith("/v1/send")
            self.posts.append(body)
        return 200

    def after(self, seconds: float = NEXT) -> list[str]:
        """The tickets told once ``seconds`` have passed."""
        self.now += seconds
        self.posts.clear()
        WIDGETS.flush()
        return sorted(post["ticket"] for post in self.posts)


@pytest.fixture
def relay(monkeypatch: pytest.MonkeyPatch) -> Iterator[Relay]:
    found = Relay()
    monkeypatch.setattr(apppush, "POST", found.send)
    monkeypatch.setattr(WIDGETS, "clock", lambda: found.now)
    WIDGETS.forget()
    yield found
    WIDGETS.forget()


@pytest.fixture(autouse=True)
def _tidy(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(notes, "LEAVE_GRACE", 0.05)
    trash.register()
    clock.fixed = None
    yield
    Live.close_all()
    clock.fixed = None


@pytest.fixture
def anna() -> Account:
    return make_account("anna")


@pytest.fixture
def as_anna(anna: Account) -> Iterator[TestClient]:
    with new_client(anna) as browser:
        yield browser
        Live.close_all()


def ok(answer: Any) -> Any:
    assert answer.is_success, answer.text
    return answer.json() if answer.content else None


def note(browser: TestClient, title: str, markdown: str = "", folder_id: str | None = None) -> str:
    return str(ok(browser.post("/api/notes", json={"title": title, "markdown": markdown,
                                                   "folder_id": folder_id}))["id"])


def phone(browser: TestClient, ticket: str) -> App:
    device = paired(browser, ticket)
    assert device.put("/widgets/push", {"ticket": ticket}).status_code == 204
    return device


def widget(device: App, *ids: str) -> dict[str, Any]:
    return dict(ok(device.get("/widget", **({"notes": list(ids)} if ids else {}))))


def titles(found: list[dict[str, Any]]) -> list[str]:
    return [one["title"] for one in found]


def write(note_id: str, account: Account, text: str) -> None:
    """Typed in an editor: an update through the live room."""
    asyncio.run(notes.change(note_id, lambda doc: edit.append_paragraph(doc, text), account_id=account.id))


def tick(note_id: str, account: Account, index: int) -> None:
    asyncio.run(notes.change(note_id, lambda doc: edit.toggle_task(doc, index), account_id=account.id))


def shown(account: Account) -> dict[str, Any]:
    with SessionLocal() as db:
        return picture(geraete_store.GeraeteStore(db), account.id)


# --- The answer the widgets ask for -----------------------------------------------------------------------------------


def test_an_account_without_notes_has_an_empty_answer(client, operator):
    device = paired(client)
    assert widget(device) == {"inbox": {"count": 0, "notes": []}, "recent": None, "pinned": [], "checklists": []}
    assert client.get("/api/app/1/widget").status_code == 401, "only a paired device"
    assert "widget" in device.get("/hello").json()["features"]


def test_the_answer_holds_what_the_widgets_draw(client, operator):
    device = paired(client)
    for number in range(5):
        note(client, f"Waiting {number}")
    trips = make_folder(client, "Trips")
    shopping = note(client, "Shopping", LIST, trips)
    ok(client.put(f"/api/notes/{shopping}/icon", json={"icon": "shopping-basket"}))
    ok(client.put(f"/api/notes/{shopping}/color", json={"color": "green"}))
    ok(client.put(f"/api/notes/{shopping}/pin", json={"pinned": True}))
    rome = note(client, "Rome", "Rome\n\nTickets are booked.\n\nHotel is not.", trips)

    found = widget(device, shopping, rome, "nothing-here")
    assert found["inbox"]["count"] == 5
    assert titles(found["inbox"]["notes"]) == ["Waiting 4", "Waiting 3", "Waiting 2", "Waiting 1"]
    assert (found["recent"]["id"], found["recent"]["text"]) == (rome, "Tickets are booked. Hotel is not.")
    [pinned] = found["pinned"]
    # The published app speaks the short names of the symbols (``services/symbols.py``).
    assert (pinned["title"], pinned["icon"], pinned["color"], pinned["right"]) == ("Shopping", "basket", "green", "owner")
    assert pinned["tasks"] == {"done": 1, "total": 3} and pinned["updated_at"].endswith("Z")
    # A note without a checklist, or one that is not there, has none in the answer.
    [groceries] = found["checklists"]
    assert groceries["id"] == shopping
    assert groceries["items"] == [{"index": 0, "text": "Milk", "checked": False},
                                  {"index": 1, "text": "Bread", "checked": True},
                                  {"index": 2, "text": "Eggs", "checked": False}]


def test_the_inbox_holds_what_lies_in_a_folder_in_the_trash(client, operator):
    """As the app's own list: a note brought back alone while its folder stays in the trash."""
    device = paired(client)
    folder = make_folder(client, "Old")
    kept = note(client, "Kept", folder_id=folder)
    with SessionLocal() as db:
        from app.models import Folder, utcnow

        db.get(Folder, folder).deleted_at = utcnow()
        db.commit()
    found = widget(device)
    assert found["inbox"]["count"] == 1 and found["inbox"]["notes"][0]["id"] == kept


def test_a_locked_note_counts_in_the_inbox_and_gives_nothing_else(client, operator, relay):
    device = phone(client, "w-phone")
    secret = note(client, "Safe", LIST)
    ok(client.put(f"/api/notes/{secret}/pin", json={"pinned": True}))
    before = widget(device, secret)
    assert before["checklists"] and before["recent"]["id"] == secret
    vault = VaultDevice(client, operator.id)
    vault.setup(VAULT_PASSWORD)
    vault.lock(secret)
    assert widget(device, secret) == {"inbox": {"count": 1, "notes": []}, "recent": None, "pinned": [],
                                      "checklists": []}
    assert "Safe" not in str(shown(operator)) and "Milk" not in str(shown(operator))
    assert relay.after() == ["w-phone"], "the widgets take its words away"


def test_what_others_keep_to_themselves_is_not_there(client, operator, anna, as_anna):
    device = paired(client)
    hers = note(as_anna, "Hers", LIST)
    assert widget(device, hers)["checklists"] == []
    with SessionLocal() as db:
        assert list(db.scalars(select(WidgetNote))) == [], "nothing is remembered of a note one may not see"
    share(as_anna, "note", hers, operator, "read")
    found = widget(device, hers)
    assert (found["checklists"][0]["right"], found["recent"]["id"]) == ("read", hers)
    assert found["inbox"] == {"count": 0, "notes": []}, "the inbox is the account's own"
    ok(client.put(f"/api/notes/{hers}/pin", json={"pinned": True}))
    assert titles(widget(device)["pinned"]) == ["Hers"]
    share(as_anna, "note", hers, operator, "edit")
    assert widget(device, hers)["checklists"][0]["right"] == "write"


def test_at_most_twenty_checklists_a_call(client, operator):
    device = paired(client)
    assert device.get("/widget", notes=["x"] * 20).status_code == 200
    assert device.get("/widget", notes=["x"] * 21).status_code == 422
    assert device.get("/widget", notes=["x" * 65]).status_code == 422


@pytest.mark.parametrize(("text", "title", "words"), [
    ("Rome\nTickets\n\n Hotel ", "Rome", "Tickets Hotel"),
    ("Tickets", "Rome", "Tickets"),
    ("Rome\nRome", "Rome", "Rome"),
    ("", "Rome", ""),
    ("a" * 300, "", "a" * 200),
])
def test_the_first_words_leave_the_title_out(text: str, title: str, words: str) -> None:
    assert first_words(text, title) == words


def test_an_items_line_break_goes_as_the_app_reads_it(client, operator):
    """The app ticks the item whose words it was shown; it reads an item's words without the break."""
    device = paired(client)
    listed = note(client, "Shopping", LIST)

    def broken(doc: Any) -> None:
        edit.append_blocks(doc, [{"type": "taskList", "content": [
            {"type": "taskItem", "attrs": {"checked": False}, "content": [{"type": "paragraph", "content": [
                {"type": "text", "text": "Rice"}, {"type": "hardBreak"}, {"type": "text", "text": "two bags"}]}]}]}])

    asyncio.run(notes.change(listed, broken, account_id=operator.id))
    assert widget(device, listed)["checklists"][0]["items"][-1]["text"] == "Ricetwo bags"


# --- The push ---------------------------------------------------------------------------------------------------------


def test_the_way_is_named_only_while_there_is_a_relay(client, operator, monkeypatch):
    device = paired(client)
    for address, named in (("https://relay.example", True), ("", False)):
        monkeypatch.setattr(type(WIDGETS.config), "relay", lambda _self, address=address: address)
        assert ("widget_push" in device.get("/hello").json()["features"]) is named


def test_every_way_what_a_widget_shows_changes_is_told(client, operator, anna, as_anna, relay):
    """The phone is Mila's (``client``); what changes it is she in a browser, a program, Anna or the server."""
    device = phone(client, "w-phone")
    trips = make_folder(client, "Trips")
    listed = note(client, "Shopping", LIST, trips)
    widget(device, listed)
    program = ok(client.post("/api/tokens", json={"name": "n8n", "level": "write"}))["token"]
    made: dict[str, str] = {}

    def new() -> None:
        made["note"] = note(client, "Idea")

    def by_program() -> None:
        with TestClient(client.app, base_url="http://testserver") as other:
            ok(other.post("/api/v1/notes", json={"title": "From n8n"}, headers={"Authorization": f"Bearer {program}"}))

    def typed_live() -> None:
        live = Live(client, made["note"], token_for(operator))
        assert live.pump(lambda: live.synced)
        live.set_title("Better idea")
        assert wait_for(lambda: "Better idea" in str(shown(operator)))
        live.disconnect()

    def theirs() -> None:
        made["hers"] = note(as_anna, "Hers")
        share(as_anna, "note", made["hers"], operator, "read")

    def put(path: str, body: dict[str, Any], key: str = "note") -> Callable[[], None]:
        return lambda: ok(client.put(f"/api/notes/{made.get(key, key)}/{path}", json=body))

    steps: list[tuple[str, Callable[[], None]]] = [
        ("a new note", new),
        ("a program's", by_program),
        ("a title typed in the editor", typed_live),
        ("a title set", put("title", {"title": "Best idea"})),
        ("its first words", lambda: write(made["note"], operator, "Paint the shed")),
        ("a symbol", put("icon", {"icon": "star"})),
        ("a colour", put("color", {"color": "green"})),
        ("pinned", put("pin", {"pinned": True})),
        ("an item ticked", lambda: tick(listed, operator, 0)),
        ("into another folder", lambda: ok(client.post("/api/folders/move", json={"note_ids": [made["note"]],
                                                                                 "target_id": trips}))),
        ("in the trash", lambda: ok(client.delete(f"/api/notes/{made['note']}"))),
        ("back again", lambda: ok(client.post(f"/api/notes/{made['note']}/restore"))),
        ("a folder in the trash", lambda: ok(client.delete(f"/api/folders/{trips}"))),
        ("and back", lambda: ok(client.post(f"/api/folders/{trips}/restore"))),
        ("shared with Mila", theirs),
        ("written by Anna", lambda: write(made["hers"], anna, "Hello Mila")),
        ("no longer shared", lambda: unshare(as_anna, "note", made["hers"], operator)),
    ]
    relay.after()
    for name, step in steps:
        step()
        assert relay.after() == ["w-phone"], f"nobody was told of: {name}"


def test_what_no_widget_shows_costs_no_push(client, operator, anna, as_anna, relay):
    device = phone(client, "w-phone")
    trips = make_folder(client, "Trips")
    on_a_widget = note(client, "Shopping", LIST, trips)
    elsewhere = note(client, "Packing", LIST, trips)
    last = note(client, "Letter", "word " * 100, trips)
    widget(device, on_a_widget)
    # The letter stays the one changed last throughout.
    with SessionLocal() as db:
        db.get(Note, last).updated_at = appsync.utcnow() + timedelta(days=1)
        db.commit()
    relay.after()

    def quiet(name: str) -> None:
        assert relay.after() == [], name

    write(elsewhere, operator, "More to pack")
    quiet("a note that is on no widget")
    tick(elsewhere, operator, 0)
    quiet("a checklist that is on no widget")
    write(on_a_widget, operator, "Not an item")
    quiet("text beside the items of a checklist")
    ok(client.put(f"/api/notes/{last}/paper", json={"paper": "lined"}))
    quiet("its paper")
    make_folder(client, "Another")
    quiet("a folder")
    hers = note(as_anna, "Hers", LIST)
    write(hers, anna, "To herself")
    quiet("what is not Mila's to see")
    share(client, "note", last, anna, "read")
    quiet("who else sees a note")
    write(last, operator, "Yours, Mila")
    with SessionLocal() as db:
        db.get(Note, last).updated_at = appsync.utcnow() + timedelta(days=1)
        db.commit()
    quiet("the end of a long note, and when it was written")
    WIDGETS.catch_up()
    quiet("a start of the server")


def test_writing_together_for_ten_minutes_costs_a_few_pushes(client, operator, anna, as_anna, relay):
    """Two write in one note, a change every second, and each has its widget "Weiterschreiben" on it: never a push a
    keystroke, and what stood there in the end is told."""
    phone(client, "w-mila")
    phone(as_anna, "w-anna")
    together = note(client, "Plan")
    share(client, "note", together, anna, "edit")
    relay.after()
    relay.now += NEXT
    pushes: list[tuple[int, str]] = []
    changes = 0
    for second in range(600):
        if second % 4 == 0:
            # The words come first in the note, or the widget would show none of them.
            asyncio.run(notes.change(together, lambda doc, second=second: edit.replace_markdown(doc, f"Line {second}"),
                                     account_id=(operator if second % 8 else anna).id))
            changes += 1
        else:
            WIDGETS.note([operator.id, anna.id])
        pushes += [(second, ticket) for ticket in relay.after(1)]
    assert changes == 150
    assert [second for second, ticket in pushes if ticket == "w-mila"] == [119, 419]
    assert [second for second, ticket in pushes if ticket == "w-anna"] == [119, 419]
    assert relay.after(WIDGETS.quiet) == [], "not yet: the last push was not long ago"
    assert relay.after(WIDGETS.gap) == ["w-anna", "w-mila"]
    assert shown(anna)["recent"]["text"] == "Line 596"
    assert relay.after() == []


def test_the_device_that_did_it_knows_already(client, operator, relay):
    here, there = phone(client, "w-phone"), phone(client, "w-pad")
    note(client, "First")
    assert relay.after() == ["w-pad", "w-phone"]
    here.new_note(NOTE_A, "From the phone")
    assert relay.after() == ["w-pad"]
    # Text through ``sync``, the way the app writes; a title and the first words are stored a moment later.
    here.sync(NOTE_A, updates={NOTE_A: here.write(NOTE_A, "Milk")})
    assert wait_for(lambda: "Milk" in str(shown(operator)))
    assert relay.after() == ["w-pad"]
    # A route of the browser with the device's key, and the live room.
    ok(client.put(f"/api/notes/{NOTE_A}/icon", json={"icon": "star"}, headers=here.headers))
    assert relay.after() == ["w-pad"]
    live = Live(client, NOTE_A, headers=there.headers)
    assert live.pump(lambda: live.synced)
    live.set_title("From the pad")
    assert wait_for(lambda: "From the pad" in str(shown(operator)))
    live.disconnect()
    assert relay.after() == ["w-phone"]
    # Somebody else at it in the same burst: both hear.
    here.new_note("BBBBBBBBBBBBBBBBBBBBBB", "Second")
    note(client, "Third")
    assert relay.after() == ["w-pad", "w-phone"]


def test_a_checklist_counts_as_long_as_a_widget_asks_for_it(client, operator, relay):
    device = phone(client, "w-phone")
    trips = make_folder(client, "Trips")
    listed = note(client, "Shopping", LIST, trips)
    note(client, "Letter", folder_id=trips)
    widget(device, listed)
    with SessionLocal() as db:
        db.get(Note, listed).updated_at = appsync.utcnow() - timedelta(days=9)
        db.commit()
    relay.after()

    writes: list[str] = []

    def counted(_connection: Any, _cursor: Any, statement: str, *_more: Any) -> None:
        if not statement.lstrip().upper().startswith(("SELECT", "PRAGMA", "WITH")):
            writes.append(statement)

    widget(device, listed)
    event.listen(engine, "before_cursor_execute", counted)
    try:
        widget(device, listed)
    finally:
        event.remove(engine, "before_cursor_execute", counted)
    assert [one for one in writes if "widget_notes" in one] == [], "asking again the same day writes nothing"

    clock.set(clock.now() + timedelta(days=2))
    widget(device, listed)
    clock.set(clock.now() + timedelta(days=2))
    assert [one["id"] for one in shown(operator)["checklists"]] == [listed]
    clock.set(clock.now() + timedelta(days=2))
    assert shown(operator)["checklists"] == [], "nobody asked for it in three days"
    other = note(client, "Packing", LIST, trips)
    widget(device, other)
    with SessionLocal() as db:
        assert list(db.scalars(select(WidgetNote.note_id))) == [other], "the old one is forgotten"


def test_everything_goes_with_the_device(client, operator):
    device = phone(client, "w-phone")
    listed = note(client, "Shopping", LIST)
    widget(device, listed)

    def rows() -> tuple[int, int]:
        with SessionLocal() as db:
            return len(list(db.scalars(select(WidgetPush)))), len(list(db.scalars(select(WidgetNote))))

    assert rows() == (1, 1)
    assert device.delete("/device").status_code == 204
    assert rows() == (0, 0)


def test_what_was_undone_is_told_to_nobody(client, operator):
    made = note(client, "Idea")
    heard: list[int | None] = []
    listener = heard.append
    appsync.CHANGED.append(listener)
    try:
        with SessionLocal() as db:
            db.get(Note, made).title = "No"
            db.flush()
            db.rollback()
            db.commit()
            assert heard == []
            db.get(Note, made).title = "Yes"
            db.commit()
        assert heard == [None]
    finally:
        appsync.CHANGED.remove(listener)


def test_a_change_is_never_lost_to_a_failing_listener(client, operator, monkeypatch):
    monkeypatch.setattr(type(WIDGETS.config), "relay", lambda _self: "https://relay.example")
    asked: list[object] = []

    def fails(*who: object) -> None:
        asked.append(who)
        raise RuntimeError("no")

    monkeypatch.setattr(widget_push.WIDGETS, "note", fails)
    made = note(client, "Kept all the same")
    assert asked
    with SessionLocal() as db:
        assert db.get(Note, made).title == "Kept all the same"
        assert db.scalar(select(Share)) is None


def test_without_a_relay_a_change_asks_the_database_nothing(client, operator, monkeypatch):
    """Most servers have no relay switched on: a change there costs nothing more than before."""
    asked: list[bool] = []
    monkeypatch.setattr(widget_push.geraete_store.GeraeteStore, "widget_accounts", lambda _self: asked.append(True) or [])
    monkeypatch.setattr(type(WIDGETS.config), "relay", lambda _self: "")
    note(client, "Quiet")
    assert asked == []
    monkeypatch.setattr(type(WIDGETS.config), "relay", lambda _self: "https://relay.example")
    note(client, "Told")
    assert asked
