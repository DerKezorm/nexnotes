"""1.5.0, ui 1.6.0: symbols are stored and spoken as lucide names of the kit's catalogue. The stored short names of
before move once (with a backup first), the published iPhone app keeps its short names through ``/api/app/1`` until it
says ``X-Nex-Symbols: lucide``, the browser, ``/api/v1`` and MCP speak lucide names only."""

from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import create_engine, select, text

from app.db import SessionLocal
from app.models import Folder, Note, Setting
from app.services import symbols

from .test_notes24 import App, paired

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / "frontend" / "src" / "vendor" / "nexui" / "symbolCatalogue.ts"
NOTE = "SyMbOlNoTe-0000000000"
FOLDER = "SyMbOlFoLdEr-000000000"


def _old_database(path: Path, rows: list[tuple[str, str]]) -> object:
    """A database of 1.4.0 as far as the symbols go: notes, folders and smart folders with their short names."""
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE settings (key VARCHAR(64) PRIMARY KEY, value JSON)"))
        for table in symbols.TABLES:
            connection.execute(text(f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY, icon VARCHAR(32))'))
        for table, icon in rows:
            connection.execute(text(f'INSERT INTO "{table}" (icon) VALUES (:icon)'), {"icon": icon})  # noqa: S608 (names of TABLES)
    return engine


def _icons(engine, table: str) -> list[str]:
    with engine.connect() as connection:
        return [row[0] for row in connection.execute(text(f'SELECT icon FROM "{table}" ORDER BY id'))]  # noqa: S608


def test_symbols_the_stored_short_names_become_lucide_names_once_after_a_backup(tmp_path):
    engine = _old_database(tmp_path / "old.db", [
        ("notes", "book"), ("notes", "book-closed"), ("notes", "phone"), ("notes", "call"), ("notes", "star"),
        ("notes", ""), ("folders", "checklist"), ("folders", "folder"), ("smart_folders", "filter"),
        ("smart_folders", "paperclip"), ("folders", "unicorn"),
    ])
    backups: list[int] = []
    assert symbols.migrate(engine, backup=lambda: backups.append(1)) == 6
    assert backups == [1]
    # The open book and the closed one swap their names without running into each other; so do phone and call.
    assert _icons(engine, "notes") == ["book-open", "book", "smartphone", "phone", "star", ""]
    assert _icons(engine, "folders") == ["list-checks", "folder", "unicorn"]
    assert _icons(engine, "smart_folders") == ["funnel", "paperclip"]
    # Once: a second start leaves the lucide names alone (``book`` is the closed book now), and backs up nothing.
    assert symbols.migrate(engine, backup=lambda: backups.append(2)) == 0
    assert _icons(engine, "notes") == ["book-open", "book", "smartphone", "phone", "star", ""]
    assert backups == [1]
    with engine.connect() as connection:
        mark = connection.execute(text("SELECT value FROM settings WHERE key = :key"), {"key": symbols.MIGRATED})
        assert json.loads(mark.scalar_one()) == symbols.LUCIDE


def test_symbols_a_database_without_short_names_is_only_marked(tmp_path):
    engine = _old_database(tmp_path / "new.db", [("notes", "star"), ("folders", "folder")])
    backups: list[int] = []
    assert symbols.migrate(engine, backup=lambda: backups.append(1)) == 0
    assert backups == []
    with engine.connect() as connection:
        assert connection.execute(text("SELECT 1 FROM settings WHERE key = :key"), {"key": symbols.MIGRATED}).first()


def test_symbols_the_start_renames_after_a_backup_and_marks(client, operator):
    from app import db as db_module
    from app.services import backups

    made = client.post("/api/folders", json={"name": "Listen", "icon": "star"}).json()
    with SessionLocal() as db:
        # As a database of 1.4.0 has it: the short name, and no mark.
        db.get(Folder, made["id"]).icon = "checklist"
        mark = db.get(Setting, symbols.MIGRATED)
        if mark is not None:
            db.delete(mark)
        db.commit()
    before = len(backups.entries())
    db_module.init_db()
    with SessionLocal() as db:
        assert db.get(Folder, made["id"]).icon == "list-checks"
        assert db.get(Setting, symbols.MIGRATED).value == symbols.LUCIDE
    assert len(backups.entries()) == before + 1
    # The next start changes nothing and backs up nothing.
    db_module.init_db()
    assert len(backups.entries()) == before + 1


def test_symbols_the_server_knows_the_kit_s_catalogue_and_its_old_names():
    source = CATALOGUE.read_text(encoding="utf-8")
    rows = re.findall(r"\{ name: '([a-z0-9-]+)', icon: \w+, group: '\w+', words: '[^']*'(?:, was: '([a-z0-9-]+)')? \}",
                      source)
    assert tuple(name for name, _was in rows) == symbols.SYMBOLS
    assert len(symbols.SYMBOLS) == 272  # ui 1.7.0: twelve more, with no short name of before
    # The kit's ``symbolFromAppName(name, 'nexnotes')``: the same 89 short names that were not the lucide name.
    assert {was: name for name, was in rows if was} == symbols.OLD_NAMES
    assert len(symbols.OLD_NAMES) == 89
    assert {symbols.to_old(symbols.from_old(old)) for old in symbols.OLD_NAMES} == set(symbols.OLD_NAMES)


def test_symbols_the_guide_uses_lucide_names():
    found = []
    for path in (ROOT / "backend" / "app" / "guide").rglob("*"):
        if path.suffix == ".md":
            found += re.findall(r"(?m)\A---\n(?:.*\n)*?icon: ([\w-]+)", path.read_text(encoding="utf-8"))
        elif path.suffix == ".json":
            found += re.findall(r'"icon":\s*"([\w-]+)"', path.read_text(encoding="utf-8"))
    assert len(found) > 20
    assert [name for name in found if name not in symbols.SYMBOLS] == []


def test_symbols_the_browser_takes_lucide_names_only(client, operator):
    note = client.post("/api/notes", json={"title": "Bücher"}).json()
    assert client.put(f"/api/notes/{note['id']}/icon", json={"icon": "checklist"}).status_code == 422
    assert client.put(f"/api/notes/{note['id']}/icon", json={"icon": "book"}).status_code == 200
    with SessionLocal() as db:
        assert db.get(Note, note["id"]).icon == "book"
    made = client.post("/api/folders", json={"name": "Listen", "icon": "list-checks"})
    assert made.status_code == 201 and made.json()["icon"] == "list-checks"


class _LucideApp(App):
    """The iPhone app once it speaks lucide names."""

    @property
    def headers(self) -> dict[str, str]:
        return {**super().headers, "X-Nex-Symbols": "lucide"}


def test_symbols_the_published_app_keeps_its_short_names(client, operator):
    device = paired(client)
    assert "lucide_symbols" in device.get("/hello").json()["features"]
    # It sends its open book, ``book``: stored as ``book-open``, answered and listed as ``book`` again.
    made = device.new_note(NOTE, "Lesen", icon="book")
    assert made["icon"] == "book"
    with SessionLocal() as db:
        assert db.get(Note, NOTE).icon == "book-open"
    folder = device.post("/folders", {"id": FOLDER, "name": "Telefon", "icon": "phone"})
    assert folder.status_code == 201 and folder.json()["icon"] == "phone"
    assert device.patch(f"/folders/{FOLDER}", {"icon": "call"}).json()["icon"] == "call"
    with SessionLocal() as db:
        assert db.get(Folder, FOLDER).icon == "phone"
    # A symbol chosen in the browser (the lucide ``book``, the closed book) reaches it as its ``book-closed``; a new
    # smart folder's funnel as its ``filter``.
    assert client.put(f"/api/notes/{NOTE}/icon", json={"icon": "book"}).status_code == 200
    smart = client.post("/api/smart-folders", json={"name": "Offen", "match": "all",
                                                    "conditions": [{"kind": "tasks", "op": "open"}]})
    assert smart.status_code == 201 and smart.json()["icon"] == "funnel"
    changes = device.changes()
    assert {note["id"]: note["icon"] for note in changes["notes"]}[NOTE] == "book-closed"
    assert {entry["id"]: entry["icon"] for entry in changes["folders"]}[FOLDER] == "call"
    assert {entry["name"]: entry["icon"] for entry in changes["smart_folders"]}["Offen"] == "filter"
    presets = device.get("/smart-folders/presets").json()["presets"]
    assert {preset["icon"] for preset in presets} == {"filter", "paperclip"}


def test_symbols_the_published_app_reads_the_classic_key_as_its_round_key(client, operator):
    """ui 1.7.0: ``key`` is lucide's classic key and was nexnotes' round key (``key-round``). The app of the short
    names gets the classic key as ``key`` (drawn as its round key) and a ``key`` it sends is its round key."""
    device = paired(client)
    note = client.post("/api/notes", json={"title": "Schlüssel"}).json()
    assert client.put(f"/api/notes/{note['id']}/icon", json={"icon": "key"}).status_code == 200
    assert {item["id"]: item["icon"] for item in device.changes()["notes"]}[note["id"]] == "key"
    made = device.new_note(NOTE, "Rund", icon="key")
    assert made["icon"] == "key"
    with SessionLocal() as db:
        assert db.get(Note, NOTE).icon == "key-round"
        assert db.get(Note, note["id"]).icon == "key"
    # The twelve new ones come under their lucide names.
    assert client.put(f"/api/notes/{note['id']}/icon", json={"icon": "test-tube-diagonal"}).status_code == 200
    assert {item["id"]: item["icon"] for item in device.changes()["notes"]}[note["id"]] == "test-tube-diagonal"


def test_symbols_an_app_that_says_lucide_gets_and_sends_lucide_names(client, operator):
    device = paired(client)
    lucide = _LucideApp(client, device.token)
    made = lucide.new_note(NOTE, "Lesen", icon="book")
    assert made["icon"] == "book"
    with SessionLocal() as db:
        assert db.get(Note, NOTE).icon == "book"
    # A short name that is no lucide name is refused like in the browser.
    assert lucide.patch(f"/notes/{NOTE}", {"icon": "checklist"}).status_code == 422
    assert lucide.patch(f"/notes/{NOTE}", {"icon": "list-checks"}).status_code == 200
    assert {note["id"]: note["icon"] for note in lucide.changes()["notes"]}[NOTE] == "list-checks"
    # The same key without the header is the app of the short names again.
    assert {note["id"]: note["icon"] for note in device.changes()["notes"]}[NOTE] == "checklist"
    with SessionLocal() as db:
        assert db.scalar(select(Note.icon).where(Note.id == NOTE)) == "list-checks"


def test_symbols_mcp_offers_the_lucide_names():
    from app.services import mcp

    assert mcp._ICON["enum"] == ["", *symbols.SYMBOLS]
