"""neximmich contract tests: nexnotes' adapter (copied once from the module's template, now nexnotes' file).

The contract tests in ``backend/tests/neximmich/`` run the module inside nexnotes (NOTES-31): its configuration and
store (``services/immich_store.py``), its routes under ``/api/immich`` and ``/api/app/1/immich``, the right "Immich
erlaubt" of konten 1.3.0, the operator's limit per file (``upload_max_mb``), and a note with a new attachment id as the
place a file is taken into (the way of ``POST /api/attachments``). The database is the one of the test session
(``tests/conftest.py`` empties it before every test).
"""

from __future__ import annotations

import itertools
from typing import Any

from immich_contract import StandardAdapter

ROLES = ("operator", "member", "other")
#: Every request names its tab, as the page does (changes are refused without it).
TAB = {"X-Nexnotes-Client": "tab-immich0"}
_names = itertools.count()


class Adapter(StandardAdapter):
    package = "app.vendor.neximmich"
    prefix = "/api/immich"
    app_prefix: str | None = "/api/app/1/immich"
    hello: str | None = "/api/app/1/hello"

    def start(self) -> None:
        from app.db import SessionLocal
        from app.models import MEMBER, OPERATOR, Account
        from app.security import hash_password
        from app.services import immich_store

        immich_store.configure()
        self.ids: dict[str, int] = {}
        self.clients: list[Any] = []
        run = next(_names)
        with SessionLocal() as db:
            for role in ROLES:
                row = Account(name=f"immich{run}{role}", display_name=f"{role.capitalize()} {run}",
                              email=f"{role}{run}@example.com", role=OPERATOR if role == "operator" else MEMBER,
                              password_hash=hash_password("correct horse battery"))
                db.add(row)
                db.commit()
                self.ids[role] = row.id

    def stop(self) -> None:
        for found in self.clients:
            found.close()

    def client(self, role: str) -> Any:
        from fastapi.testclient import TestClient

        from app.db import SessionLocal
        from app.main import app
        from app.models import Account
        from app.security import SESSION_COOKIE, start_session

        made = TestClient(app, base_url="https://notes.example.com", headers=TAB)
        if role in self.ids:
            with SessionLocal() as db:
                row = db.get(Account, self.ids[role])
                assert row is not None
                made.cookies.set(SESSION_COOKIE, start_session(db, row, "127.0.0.1", "contract"))
        self.clients.append(made)
        return made

    def device(self, role: str) -> Any:
        from fastapi.testclient import TestClient

        from app.main import app
        from tests.test_notes24 import pairing, pickup

        browser = self.client(role)
        answer = pickup(browser, pairing(browser), f"{role}'s iPhone")
        assert answer.status_code == 200, answer.text
        made = TestClient(app, base_url="https://notes.example.com",
                          headers={"Authorization": f"Bearer {answer.json()['token']}"})
        self.clients.append(made)
        return made

    def set_right(self, role: str, allowed: bool) -> None:
        from app.db import SessionLocal
        from app.services.konten_store import KontenStore
        from app.vendor import nexkonten

        with SessionLocal() as db:
            nexkonten.manage.set_right(KontenStore(db), self.ids[role], "immich", allowed,
                                       actor_id=self.ids["operator"])
            db.commit()

    def set_limit_mb(self, megabytes: int) -> None:
        from app.db import SessionLocal
        from app.services import settings_service

        with SessionLocal() as db:
            settings_service.save(db, {"upload_max_mb": megabytes})

    def target(self, role: str) -> dict[str, Any]:
        from app.services.attachments import new_id

        made = self.client(role).post("/api/notes", json={"title": f"Urlaub {next(_names)}"})
        assert made.status_code in (200, 201), made.text
        return {"note_id": made.json()["id"], "id": new_id()}

    def holds(self, role: str, target: dict[str, Any], answer: dict[str, Any]) -> bool:
        found = self.client(role).get(f"/api/attachments/{answer['id']}")
        return (found.status_code == 200 and found.json()["note_id"] == target["note_id"]
                and answer["id"] == target["id"] and found.json()["size"] > 0)

    def kept_name(self, role: str, target: dict[str, Any], answer: dict[str, Any]) -> str | None:
        # The attachment's name as the note shows it, read through nexnotes' own route.
        found = self.client(role).get(f"/api/attachments/{answer['id']}")
        return str(found.json()["name"]) if found.status_code == 200 else ""

    def stored_link(self, role: str) -> str:
        from app.db import SessionLocal
        from app.models_immich import ImmichLink

        with SessionLocal() as db:
            row = db.get(ImmichLink, self.ids[role])
            return row.sealed if row is not None else ""
