"""nexteilen contract tests: nexnotes' adapter (copied once from the module's template, now nexnotes' file).

The contract tests in ``backend/tests/nexteilen/`` run the module inside nexnotes: its configuration
(``services/teilen_store.py``), its routes under ``/api/sharing`` and ``/api/app/1/sharing``, the folders as the
things (``read``/``edit``), a note as the thing with a link for guests (its read link, ``/l/<token>``), the inbox as
what cannot be shared, "Mit mir geteilt" and the folder tree as what a person sees. The database is the one of the
test session (``tests/conftest.py`` empties it before every test).
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

from teilen_contract import StandardAdapter

ROLES = ("owner", "friend", "other")
#: Every request names its tab, as the page does (changes are refused without it).
TAB = {"X-Nexnotes-Client": "tab-teilen0"}
_names = itertools.count()


class Adapter(StandardAdapter):
    package = "app.vendor.nexteilen"
    post_package = "app.vendor.nexpost"
    prefix = "/api/sharing"
    app_prefix: str | None = "/api/app/1/sharing"
    hello: str | None = "/api/app/1/hello"
    #: The page's sources and the guide of the server (its pages and their file names speak to people).
    words_places: tuple[str, ...] = ("frontend/src", "backend/app/guide")

    def start(self) -> None:
        from app.db import SessionLocal
        from app.models import MEMBER, OPERATOR, Account
        from app.security import hash_password
        from app.services import settings_service, teilen_store

        teilen_store.configure()
        self.ids: dict[str, int] = {}
        self.clients: list[Any] = []
        run = next(_names)
        with SessionLocal() as db:
            for role in ROLES:
                row = Account(name=f"teilen{run}{role}", display_name=f"{role.capitalize()} {run}",
                              email=f"{role}{run}@example.com", role=OPERATOR if role == "owner" else MEMBER,
                              password_hash=hash_password("correct horse battery"))
                db.add(row)
                db.commit()
                self.ids[role] = row.id
            settings_service.save(db, {"share_links": True})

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

    def account_id(self, role: str) -> Any:
        return self.ids[role]

    def address(self, role: str) -> str:
        from app.db import SessionLocal
        from app.models import Account

        with SessionLocal() as db:
            row = db.get(Account, self.ids[role])
            assert row is not None
            return row.email

    def thing(self) -> tuple[str, Any]:
        # A folder of the owner: read or edit, no link for guests.
        made = self.client("owner").post("/api/folders", json={"name": f"Familie {next(_names)}"})
        assert made.status_code == 201, made.text
        return "folder", made.json()["id"]

    def guest_thing(self) -> tuple[str, Any] | None:
        # A note of the owner: read or edit, and its read link.
        made = self.client("owner").post("/api/notes", json={"title": f"Linsensuppe {next(_names)}"})
        assert made.status_code in (200, 201), made.text
        return "note", made.json()["id"]

    def unshareable(self) -> tuple[str, Any] | None:
        from app.db import SessionLocal
        from app.services.inbox import inbox_for

        with SessionLocal() as db:
            inbox = inbox_for(db, self.ids["owner"]).id
            db.commit()
            return "folder", inbox

    def sees(self, role: str, kind: str, thing_id: Any) -> bool:
        if role == "owner":
            tree = self.client(role).get("/api/folders")
            assert tree.status_code == 200, tree.text
            return any(entry["id"] == thing_id for entry in tree.json()["folders"])
        listed = self.client(role).get("/api/shares/with-me")
        assert listed.status_code == 200, listed.text
        return any(item["kind"] == kind and item["id"] == thing_id
                   for group in listed.json()["groups"] for item in group["items"])

    def guest_opens(self, url: str) -> bool:
        from fastapi.testclient import TestClient

        from app.main import app

        with TestClient(app, base_url="https://notes.example.com") as guest:
            return guest.get(urlsplit(url).path).status_code == 200

    def allow_guest_links(self, allowed: bool) -> None:
        from app.db import SessionLocal
        from app.services import settings_service

        with SessionLocal() as db:
            settings_service.save(db, {"share_links": allowed})

    def switch_share_mail(self, role: str, on: bool) -> None:
        # My account › Notifications: the switch of the mail of a share, through nexnotes' own route.
        response = self.client(role).put("/api/me/share-mail", json={"on": on})
        assert response.status_code == 200, response.text
        assert response.json()["share_mail"] is on

    def block(self, role: str) -> None:
        from app.db import SessionLocal
        from app.models import Account, utcnow

        with SessionLocal() as db:
            row = db.get(Account, self.ids[role])
            assert row is not None
            row.blocked_at = utcnow()
            db.commit()

    @contextmanager
    def store(self) -> Iterator[Any]:
        from app.db import SessionLocal
        from app.services.teilen_store import TeilenStore

        with SessionLocal() as db:
            yield TeilenStore(db, base="https://notes.example.com")
