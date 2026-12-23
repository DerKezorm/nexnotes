"""The widgets of the app for iPhone, iPad and Mac (NOTESIOS-24): what they draw (``drawn``, ``GET /api/app/1/widget``)
and that they follow without the app being opened, through WidgetKit's own push (iOS 26) and the shared module geraete
(``nexgeraete.WidgetPushes``: when, how often and to whom one goes; the ticket of a device at ``PUT
/api/app/1/widgets/push``). The rows are ``GeraeteStore``'s (``models_app.WidgetPush``).

**The picture is the answer without its times.** What ``drawn`` gives the widgets is what counts as a change of them:
titles, symbols and colours, the first words of the note changed last, the items of the checklists on a widget. When a
note was changed is drawn too, but a note somebody types in would cost a push for every minute of it: the time follows
with the next push or when the widget draws itself anew.

**Everybody with a widget is noted at every change** (``appsync.CHANGED``: whatever takes a number of the counter,
whichever way it came), as ``wait`` wakes everybody: who sees the thing that changed is not worked out there.
``picture`` decides in the end, so nobody hears of what their widgets do not show. Writing together stores several
changes a second; the module gathers them (20 s of calm, 120 s at the latest, at most every 300 s per account).

**A locked note counts in the inbox and gives nothing else** (NOTES-16), as in the app's own widgets.

**No switch of its own**: the kind ``changed`` is a notification people see and turn off for that reason; the widgets
hear all the same.
"""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import FOLDER_INBOX, ApiToken, Folder, Note
from ..models_app import WidgetNote
from ..models_shares import SharePin
from ..notedoc import edit
from ..vendor import nexgeraete
from . import appsync, geraete_store, note_cards
from .geraete_config import CONFIG, clock

#: How many notes the widgets show: the newest of the inbox, and the pinned ones.
INBOX = 4
PINNED = 12
#: The first words of the note changed last: how many characters the widget draws, and how many are looked through.
WORDS = 200
LOOKED_AT = 1000
#: The items of one checklist, and how long each may be (the app shortens them itself, to 200 characters as it counts
#: them: ticking compares the words).
ITEMS = 200
ITEM = 1000
#: Checklists one call may ask for: one per widget on the screens of a device.
MOST_ASKED = 20
#: A checklist no widget asked for in this time is on no widget any more. Widgets draw anew at least every day.
ASKED = timedelta(days=3)
#: How often a row says anew that its checklist is still asked for: reading writes at most once in this time.
ASKED_AGAIN = timedelta(days=1)


# --- What the widgets draw ------------------------------------------------------------------------------------------

_COLUMNS = (Note.id, Note.owner_id, Note.folder_id, Note.title, Note.icon, Note.color, Note.tasks_done,
            Note.tasks_total, Note.updated_at)


def _open(account_id: int) -> Any:
    """The notes whose words a widget may show: seen by the account, alive, not locked."""
    return and_(appsync._visible_notes(account_id), Note.deleted_at.is_(None), Note.locked.is_not(True))


def _newest(db: Session, account_id: int, *where: Any, limit: int, more: tuple[Any, ...] = ()) -> list[Any]:
    return list(db.execute(select(*_COLUMNS, *more).where(_open(account_id), *where)
                           .order_by(Note.updated_at.desc(), Note.id).limit(limit)))


def _note(row: Any, right: str) -> dict[str, Any]:
    return {
        "id": row.id, "title": row.title, "icon": row.icon or "", "color": row.color or "", "right": right,
        "tasks": {"done": int(row.tasks_done or 0), "total": int(row.tasks_total or 0)},
        "updated_at": appsync._iso(row.updated_at),
    }


def first_words(text: str, title: str) -> str:
    """The words after the title, in one run: the title's line goes, lines become blanks."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines and lines[0] == title.strip():
        lines = lines[1:]
    return " ".join(lines)[:WORDS]


def _items(db: Session, note_id: str) -> list[dict[str, Any]]:
    """The items of the note's checklists in reading order, as the app counts them (``index``). A line break inside an
    item goes, as the app reads an item's words."""
    note = db.get(Note, note_id)
    if note is None:
        return []
    tasks = edit.list_tasks(note_cards._document(db, note))
    return [{"index": task.index, "text": task.text.replace("\n", "").strip()[:ITEM], "checked": task.checked}
            for task in tasks[:ITEMS]]


def drawn(db: Session, account_id: int, checklists: Iterable[str] = ()) -> dict[str, Any]:
    """Everything the widgets of this account draw: how many notes wait in the inbox (locked ones too, as the app's tile
    counts them) and the newest, the note changed last with its first words, the pinned notes, and the checklists asked
    for. The inbox holds what lies in it, and what lies in a folder that is in the trash."""
    rights = appsync.rights_of(db, account_id)

    def right(row: Any) -> str:
        return "owner" if row.owner_id == account_id else rights.note(row)

    waiting = and_(Note.owner_id == account_id, Note.folder_id.in_(
        select(Folder.id).where(Folder.owner_id == account_id,
                                or_(Folder.kind == FOLDER_INBOX, Folder.deleted_at.is_not(None)))))
    count = db.scalar(select(func.count()).select_from(Note).where(waiting, Note.deleted_at.is_(None)))
    recent = _newest(db, account_id, limit=1, more=(func.substr(Note.text, 1, LOOKED_AT).label("words"),))
    pinned = or_(and_(Note.owner_id == account_id, Note.pinned_at.is_not(None)),
                 and_(Note.owner_id != account_id,
                      Note.id.in_(select(SharePin.note_id).where(SharePin.account_id == account_id))))
    wanted = list(dict.fromkeys(checklists))
    asked_for = {row.id: row for row in _newest(db, account_id, Note.id.in_(wanted), Note.tasks_total > 0,
                                                limit=len(wanted))} if wanted else {}
    return {
        "inbox": {"count": int(count or 0),
                  "notes": [_note(row, right(row)) for row in _newest(db, account_id, waiting, limit=INBOX)]},
        "recent": next(({**_note(row, right(row)), "text": first_words(row.words or "", row.title)}
                        for row in recent), None),
        "pinned": [_note(row, right(row)) for row in _newest(db, account_id, pinned, limit=PINNED)],
        "checklists": [{**_note(asked_for[note_id], right(asked_for[note_id])), "items": _items(db, note_id)}
                       for note_id in wanted if note_id in asked_for],
    }


# --- Which checklists are on a widget -------------------------------------------------------------------------------


def asked(db: Session, device_id: int, account_id: int, notes: Iterable[str]) -> None:
    """The widgets of this device show the checklists of these notes: remembered for ``picture``, only notes the
    account sees, and written only when it is news (or once a day)."""
    wanted = set(notes)
    if not wanted:
        return
    now = clock.now()
    known = {row.note_id: row for row in db.scalars(select(WidgetNote).where(WidgetNote.device_id == device_id))}
    stale = [row for row in known.values() if row.asked_at < now - ASKED]
    news = [note_id for note_id in db.scalars(select(Note.id).where(Note.id.in_(wanted), _open(account_id)))
            if note_id not in known or known[note_id].asked_at < now - ASKED_AGAIN]
    if not news and not stale:
        return
    for row in stale:
        if row.note_id not in news:
            db.delete(row)
    for note_id in news:
        if note_id in known:
            known[note_id].asked_at = now
        else:
            db.add(WidgetNote(device_id=device_id, note_id=note_id, asked_at=now))
    db.commit()


def _on_widgets(db: Session, account_id: int, now: datetime) -> list[str]:
    """The notes whose checklist a widget of any device of the account shows."""
    return list(db.scalars(select(WidgetNote.note_id).distinct()
                           .join(ApiToken, ApiToken.id == WidgetNote.device_id)
                           .where(ApiToken.account_id == account_id, WidgetNote.asked_at >= now - ASKED)
                           .order_by(WidgetNote.note_id)))


# --- Telling them ---------------------------------------------------------------------------------------------------


def _timeless(value: Any) -> Any:
    """``drawn`` without the times of the notes (see above)."""
    if isinstance(value, dict):
        return {key: _timeless(item) for key, item in value.items() if key != "updated_at"}
    if isinstance(value, list):
        return [_timeless(item) for item in value]
    return value


def picture(store: geraete_store.GeraeteStore, account_id: Any) -> dict[str, Any]:
    """What counts as a change of this account's widgets: what they draw, but for the times."""
    me = int(account_id)
    found: dict[str, Any] = _timeless(drawn(store.db, me, _on_widgets(store.db, me, clock.now())))
    return found


#: The one of this server: its routes come with ``routers/app_pairing.py``, ``main`` starts its beat.
WIDGETS = nexgeraete.WidgetPushes(CONFIG, contextmanager(geraete_store.store), picture,
                                  send=lambda url, body: geraete_store.send(url, body))


def changed(device_id: int | None) -> None:
    """Something changed on this server (``appsync.CHANGED``), made on this paired device."""
    if not WIDGETS.config.relay():
        return
    with SessionLocal() as db:
        accounts = geraete_store.GeraeteStore(db).widget_accounts()
    WIDGETS.note(accounts, device_id)


if changed not in appsync.CHANGED:
    appsync.CHANGED.append(changed)


__all__ = ["MOST_ASKED", "WIDGETS", "asked", "changed", "drawn", "first_words", "picture"]
