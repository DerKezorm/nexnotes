"""Smart folders (NOTES-7): saved conditions with a name, shown as a folder.

What a smart folder shows is asked anew whenever it is opened (AC-4): the conditions are the search's
(``search.matching``), over the account's own notes and those shared with it, never the trash. The list it gives is
built like any other list of notes (``notes_list.items``: tags, pictures, shares, the lock), and the way the account
looks at it (rows or tiles, the sort) is kept per smart folder like a folder's (``note_list_views``, key ``s:<id>``).

Changing, renaming or deleting a smart folder never touches a note (AC-6). Deleting is for good: there is nothing in
it to bring back.

Every account gets three of them when it is made (AC-7), whichever way it comes (password, invitation, a provider):
"Offene Checklisten", "Zuletzt bearbeitet" and "Anhänge". They carry a ``preset`` and no name, so the interface names
them in its own language until the member renames them; otherwise they are like any other. "Anhänge" took the place of
the sidebar's fixed entry: whoever deletes it makes it anew from the condition "Anhang"; it opens as the gallery of its
notes' attachments (``gallery``, view mode ``gallery``). "Mit mir geteilt" was a preset too until 23.11.2026; it is a
fixed place again (the tiles at the top of the sidebar), so the preset went: ``seed_existing`` takes the ones there were
away, with a tombstone for the app, and its names stay taken (``RESERVED_NAMES``).
"""

from __future__ import annotations

import logging
import unicodedata
from datetime import datetime
from typing import Any

from sqlalchemy import delete, event, func, insert, not_, select
from sqlalchemy import update as sql_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..errors import error
from ..models import Account, Note, NoteListView, Setting, new_uuid, utcnow
from ..models_smart import SmartFolder
from . import attachments, export, notes_list, search
from .folders import FOLDER_ICONS, folder_color

logger = logging.getLogger("nexnotes.smart")

NAME_MAX = 60
#: How many notes the preview while making one shows (AC-3); the count is of all.
PREVIEW = 20

OPEN_TASKS = "open_tasks"
RECENT = "recent"
ATTACHMENTS = "attachments"
#: The preset "Mit mir geteilt" there was until 23.11.2026: no account gets it, none can make it, those there were go.
SHARED_WITH_ME = "shared_with_me"
#: The ones every account gets (AC-7): "Offene Checklisten", "Zuletzt bearbeitet" (changed in the last 7 days), and in
#: the place of the sidebar's fixed entry "Anhänge".
PRESETS: dict[str, dict[str, Any]] = {
    OPEN_TASKS: {"match": "all", "conditions": [{"kind": "tasks", "op": "open"}]},
    RECENT: {"match": "all", "conditions": [{"kind": "date", "field": "updated", "period": "week"}]},
    ATTACHMENTS: {"match": "all", "conditions": [{"kind": "attachment", "type": "any"}]},
}
#: The names the interface gives them, in every language it has (``smart.preset.…`` of the page's texts, compared in
#: ``tests/test_server_words.py``): a folder of one's own may not take one (EC-6).
PRESET_NAMES: dict[str, dict[str, str]] = {
    OPEN_TASKS: {"de": "Offene Checklisten", "en": "Open checklists", "fr": "Listes de contrôle en cours",
                 "es": "Listas de casillas sin terminar"},
    RECENT: {"de": "Zuletzt bearbeitet", "en": "Recently edited", "fr": "Modifiées récemment",
             "es": "Editadas hace poco"},
    ATTACHMENTS: {"de": "Anhänge", "en": "Attachments", "fr": "Pièces jointes",
                  "es": "Adjuntos"},
}
#: The names of the fixed places beside the smart folders, in every language: no smart folder may take one (EC-6).
RESERVED_NAMES: tuple[str, ...] = tuple(words["shared"] for words in export.WORDS.values())
#: The symbol of a smart folder unless its owner picks another (as a folder's ``DEFAULT_FOLDER_ICON``).
DEFAULT_ICON = "funnel"
#: The symbols the presets come with: those of the sidebar's entries they took the place of.
PRESET_ICONS: dict[str, str] = {
    OPEN_TASKS: DEFAULT_ICON,
    RECENT: DEFAULT_ICON,
    ATTACHMENTS: "paperclip",
}
#: How a preset is looked at as long as the account chose no view of its own: "Anhänge" as the gallery.
PRESET_MODES: dict[str, str] = {ATTACHMENTS: "gallery"}
#: Marks that the accounts from before smart folders got theirs, once.
SEEDED = "smart_folders_seeded"
#: Marks that the accounts from before got "Anhänge", once (it came later than the first two; until 23.11.2026 also
#: "Mit mir geteilt").
SEEDED_PLACES = "smart_folders_seeded_places"
#: Marks that the presets from before symbols got theirs, once (the column came with the filter for every row).
SEEDED_ICONS = "smart_folders_seeded_icons"
#: Marks that the keys of the presets moved out of the names' reach (``PRESET_KEY_MARK``), once.
SEEDED_KEYS = "smart_folders_seeded_keys"
#: The presets ``SEEDED_PLACES`` gives.
PLACES = (ATTACHMENTS,)


def now() -> datetime:
    """The moment the periods count from (a test sets the clock here, EC-3)."""
    return utcnow()


def view_key(folder_id: str) -> str:
    """The key of a smart folder's view in ``note_list_views``."""
    return f"s:{folder_id}"


def name_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).strip().casefold()


#: Starts the key of a preset that keeps its name in the interface's language: a control character, which no name
#: may hold (``_clean_name``), so a folder of one's own named ``preset:recent`` is no clash (EC-6).
PRESET_KEY_MARK = "\x1f"


def _preset_key(preset: str) -> str:
    return f"{PRESET_KEY_MARK}preset:{preset}"


# --- Reading and writing ------------------------------------------------------------------------------------------


def out(folder: SmartFolder) -> dict[str, Any]:
    return {
        "id": folder.id,
        "name": folder.name,
        "preset": folder.preset,
        "match": folder.match,
        "icon": folder.icon,
        "color": folder.color,
        "conditions": folder.conditions or [],
        "position": folder.position,
        "created_at": folder.created_at.isoformat() if folder.created_at else None,
        "updated_at": folder.updated_at.isoformat() if folder.updated_at else None,
    }


def _not_found() -> Exception:
    return error("smart_folder_not_found", "The smart folder does not exist.", 404)


def list_for(db: Session, account: Account) -> list[SmartFolder]:
    """The account's smart folders in their order (AC-8)."""
    return list(db.scalars(select(SmartFolder).where(SmartFolder.owner_id == account.id)
                           .order_by(SmartFolder.position, SmartFolder.created_at, SmartFolder.id)))


def own(db: Session, account: Account, folder_id: str) -> SmartFolder:
    """One of the account's smart folders; ``smart_folder_not_found`` for anything else, another account's too."""
    folder = db.get(SmartFolder, folder_id) if len(folder_id) <= 36 else None
    if folder is None or folder.owner_id != account.id:
        raise _not_found()
    return folder


def _clean_name(raw: str) -> str:
    name = unicodedata.normalize("NFC", raw or "").strip()
    if not name or len(name) > NAME_MAX or any(unicodedata.category(char) in ("Cc", "Cf") for char in name):
        raise error("smart_folder_name_invalid", f"A smart folder needs a name of at most {NAME_MAX} characters.",
                    422, maximum=NAME_MAX)
    return name


def _taken(db: Session, account: Account, key: str, besides: str | None) -> str | None:
    """The name of another smart folder of the account, or of a fixed place, that ``key`` would repeat (EC-6), or
    ``None``."""
    for name in RESERVED_NAMES:
        if name_key(name) == key:
            return name
    for folder in list_for(db, account):
        if folder.id == besides:
            continue
        names = (folder.name,) if folder.name else PRESET_NAMES.get(folder.preset, {}).values()
        for name in names:
            if name_key(name) == key:
                return name
    return None


def _check_free(db: Session, account: Account, name: str, besides: str | None = None) -> None:
    """EC-6: the answer names the smart folder there is already, as it is written."""
    taken = _taken(db, account, name_key(name), besides)
    if taken is not None:
        raise error("smart_folder_exists", f"There is already a smart folder named {taken}.", 409, name=taken)


def _icon(icon: str) -> str:
    """A symbol from the folders' row, or empty; else 422 with the folders' refusal."""
    if icon not in ("", *FOLDER_ICONS):
        raise error("folder_style_unknown", "Choose a symbol from the list.", 422)
    return icon


def create(db: Session, account: Account, name: str, match: str, conditions: Any, *, icon: str | None = None,
           color: str | None = None, folder_id: str | None = None) -> SmartFolder:
    """A new smart folder at the end of the list (AC-1, AC-2, AC-5), with the filter as its symbol unless another
    is given, and a colour by the folders' rules (``folders.folder_color``). ``folder_id``: the id the iOS app made
    (NOTES-24); without it the server makes one."""
    clean = _clean_name(name)
    checked = search.read_conditions(conditions)
    look_icon = _icon(DEFAULT_ICON if icon is None else icon)
    look_color = folder_color(color or "")
    _check_free(db, account, clean)
    last = db.scalar(select(func.max(SmartFolder.position)).where(SmartFolder.owner_id == account.id))
    folder = SmartFolder(owner_id=account.id, name=clean, name_key=name_key(clean), match=_match(match),
                         conditions=checked, icon=look_icon, color=look_color,
                         position=(last + 1) if last is not None else 0)
    if folder_id:
        folder.id = folder_id
    db.add(folder)
    _commit_named(db, clean)
    return folder


def create_preset(db: Session, account: Account, preset: str, *, icon: str | None = None, color: str | None = None,
                  folder_id: str | None = None) -> SmartFolder:
    """One of the folders every account gets (AC-7) made anew, at the end of the list, its name in the interface's
    language: ``smart_folder_exists`` when the account has it, or a folder of its own by one of its names."""
    if preset not in PRESETS:
        raise error("smart_condition_invalid", "A condition of the smart folder is not valid.", 422, reason="preset")
    have = db.scalar(select(SmartFolder.id).where(SmartFolder.owner_id == account.id, SmartFolder.preset == preset))
    for name in PRESET_NAMES[preset].values():
        if have is not None or _taken(db, account, name_key(name), None) is not None:
            raise error("smart_folder_exists", f"There is already a smart folder named {name}.", 409, name=name)
    last = db.scalar(select(func.max(SmartFolder.position)).where(SmartFolder.owner_id == account.id))
    folder = SmartFolder(owner_id=account.id, name="", name_key=_preset_key(preset), preset=preset,
                         match=PRESETS[preset]["match"], conditions=PRESETS[preset]["conditions"],
                         icon=_icon(PRESET_ICONS[preset] if icon is None else icon), color=folder_color(color or ""),
                         position=(last + 1) if last is not None else 0)
    if folder_id:
        folder.id = folder_id
    db.add(folder)
    _commit_named(db, PRESET_NAMES[preset]["de"])
    return folder


def _match(value: str) -> str:
    if value not in search.MATCHES:
        raise error("smart_condition_invalid", "A condition of the smart folder is not valid.", 422, reason="match")
    return value


def _commit_named(db: Session, name: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        # The same name from a second device at the same moment.
        db.rollback()
        raise error("smart_folder_exists", f"There is already a smart folder named {name}.", 409, name=name) from None


def update(db: Session, account: Account, folder_id: str, *, name: str | None = None, match: str | None = None,
           conditions: Any = None, icon: str | None = None, color: str | None = None) -> SmartFolder:
    """Renames it, changes its conditions or its symbol and colour; the notes stay as they are (AC-6). A folder that
    came with the account keeps its name in the interface's language as long as it is given no other (``name``
    empty)."""
    folder = own(db, account, folder_id)
    if icon is not None:
        folder.icon = _icon(icon)
    if color is not None:
        folder.color = folder_color(color)
    if name is not None:
        if not name.strip() and folder.preset:
            folder.name, folder.name_key = "", _preset_key(folder.preset)
        else:
            clean = _clean_name(name)
            # The name it has already stays allowed: a new language of the page may have reserved it since.
            if name_key(clean) != folder.name_key:
                _check_free(db, account, clean, besides=folder.id)
            folder.name, folder.name_key = clean, name_key(clean)
    if match is not None:
        folder.match = _match(match)
    if conditions is not None:
        folder.conditions = search.read_conditions(conditions)
    folder.updated_at = utcnow()
    _commit_named(db, folder.name or folder.preset)
    return folder


def remove(db: Session, account: Account, folder_id: str) -> None:
    """Gone for good, with the way the account looked at it; not one note changes (AC-6)."""
    folder = own(db, account, folder_id)
    db.execute(delete(NoteListView).where(NoteListView.account_id == account.id,
                                          NoteListView.key == view_key(folder.id)))
    db.delete(folder)
    db.commit()


def reorder(db: Session, account: Account, ids: list[str]) -> list[SmartFolder]:
    """The order the member dragged them into (AC-8); folders not named keep their order after those named."""
    folders = list_for(db, account)
    by_id = {folder.id: folder for folder in folders}
    if len(set(ids)) != len(ids):
        raise error("smart_folder_order_invalid", "Every smart folder may be named once in the order.", 422)
    if any(folder_id not in by_id for folder_id in ids):
        raise _not_found()
    ordered = [by_id[folder_id] for folder_id in ids] + [folder for folder in folders if folder.id not in ids]
    for position, folder in enumerate(ordered):
        folder.position = position
    db.commit()
    return ordered


# --- What a smart folder shows ------------------------------------------------------------------------------------


def _asked(account: Account, tz: str | None) -> search.Asked:
    return search.Asked(account=account, tz=search.zone(tz), now=now())


def _rows(db: Session, where: Any, limit: int | None = None) -> list[Any]:
    statement = select(*notes_list.LIST_COLUMNS).where(where).order_by(*notes_list.NEWEST_FIRST)
    if limit is not None:
        statement = statement.limit(limit)
    return list(db.execute(statement))


def read(db: Session, account: Account, folder_id: str, tz: str | None) -> dict[str, Any]:
    """The notes that fit now, as a list like a folder's (AC-4): the account's view of it, how many own and shared
    ones, the items newest change first; ``broken`` names the conditions that point nowhere (EC-1)."""
    folder = own(db, account, folder_id)
    asked = _asked(account, tz)
    rows = _rows(db, search.matching(db, asked, folder.conditions or [], folder.match))
    mine = sum(1 for row in rows if row.owner_id == account.id)
    key = view_key(folder.id)
    return {
        "key": key,
        "view": _view(db, account, folder),
        "counts": {"own": mine, "shared": len(rows) - mine},
        "items": notes_list.items(db, account, rows),
        "folder": out(folder),
        "broken": asked.broken,
    }


def stamp(db: Session, account: Account, folder_id: str, tz: str | None) -> str:
    """Changes whenever the smart folder would show something else: its notes, its conditions, the day."""
    folder = own(db, account, folder_id)
    asked = _asked(account, tz)
    where = search.matching(db, asked, folder.conditions or [], folder.match)
    found = db.execute(select(func.count(), func.max(Note.updated_at), func.max(Note.listed_at)).where(where)).one()
    today = asked.now.astimezone(asked.tz).date().isoformat()
    parts = [str(found[0]), _iso(found[1]), _iso(found[2]), _iso(folder.updated_at), today, str(len(asked.broken))]
    return "|".join(parts)


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value else ""


def preview(db: Session, account: Account, match: str, conditions: Any, tz: str | None) -> dict[str, Any]:
    """What fits the conditions while they are being made, with how many (AC-3)."""
    checked = search.read_conditions(conditions)
    asked = _asked(account, tz)
    where = search.matching(db, asked, checked, _match(match))
    total = int(db.scalar(select(func.count()).select_from(Note).where(where)) or 0)
    return {"total": total, "items": notes_list.items(db, account, _rows(db, where, PREVIEW)),
            "broken": asked.broken}


def _view(db: Session, account: Account, folder: SmartFolder) -> dict[str, Any]:
    """The account's view of the smart folder; a preset without one of the account's own in its own mode."""
    key = view_key(folder.id)
    view = notes_list.view_of(db, account, key)
    mode = PRESET_MODES.get(folder.preset)
    if mode and db.scalar(select(NoteListView.id).where(NoteListView.account_id == account.id,
                                                       NoteListView.key == key)) is None:
        view["mode"] = mode
    return view


def save_view(db: Session, account: Account, folder_id: str, wanted: dict[str, Any]) -> dict[str, Any]:
    folder = own(db, account, folder_id)
    if wanted.get("mode") is None and PRESET_MODES.get(folder.preset):
        # The first view of its own keeps the mode the preset was shown in.
        wanted = {**wanted, "mode": _view(db, account, folder)["mode"]}
    notes_list.save_view_of(db, account, view_key(folder.id), wanted)
    return _view(db, account, folder)


def gallery(db: Session, account: Account, folder_id: str, tz: str | None, kind: str | None = None,
            sort: str = "newest", offset: int = 0, limit: int = 120) -> dict[str, Any]:
    """The attachments of the notes that fit now, as the gallery shows them (the view ``gallery``): its own notes'
    and what the owners put into the notes shared with the account, never of a locked note."""
    folder = own(db, account, folder_id)
    where = search.matching(db, _asked(account, tz), folder.conditions or [], folder.match)
    # The notes as a statement of their own: its subqueries must not borrow the gallery's note.
    fitting = select(Note.id).where(where, not_(search.locked())).correlate(None)
    return attachments.gallery(db, account, kind, sort, offset, limit, notes=Note.id.in_(fitting))


# --- The ones every account gets (AC-7) ---------------------------------------------------------------------------


def _preset_rows(account_id: int, presets: tuple[str, ...] = tuple(PRESETS), start: int = 0,
                 seq: int = 0) -> list[dict[str, Any]]:
    """``seq``: their number for the app's ``changes`` (NOTES-24): rows written without the ORM take it here."""
    made = utcnow()
    return [{"id": new_uuid(), "owner_id": account_id, "name": "", "name_key": _preset_key(preset), "preset": preset,
             "match": PRESETS[preset]["match"], "conditions": PRESETS[preset]["conditions"], "position": position,
             "icon": PRESET_ICONS[preset], "color": "", "sync_seq": seq,
             "created_at": made, "updated_at": made}
            for position, preset in enumerate(presets, start)]


@event.listens_for(Account, "after_insert")
def _account_made(_mapper: Any, connection: Any, target: Account) -> None:
    """A new account, whichever way it came: its smart folders, in the same transaction."""
    from . import appsync

    connection.execute(insert(SmartFolder), _preset_rows(target.id, seq=appsync.take_on(connection)))


def _missing_places(db: Session, account_id: int) -> list[str]:
    """Of the places (``PLACES``), those the account has neither as a preset nor by a name of its own."""
    folders = list(db.scalars(select(SmartFolder).where(SmartFolder.owner_id == account_id)))
    presets = {folder.preset for folder in folders}
    names = {name_key(folder.name) for folder in folders if folder.name}
    return [preset for preset in PLACES
            if preset not in presets and not any(name_key(name) in names for name in PRESET_NAMES[preset].values())]


def _number(db: Session) -> int:
    from . import appsync

    return appsync._take(db)


def drop_shared_with_me(db: Session) -> int:
    """The preset "Mit mir geteilt" goes from every account, with the way it was looked at; each leaves a tombstone, so
    the app hears of it in ``changes`` (the bulk delete writes them, ``appsync._number_bulk``). Asked at every start:
    when there is none, nothing happens. Gives how many went (not committed)."""
    ids = list(db.scalars(select(SmartFolder.id).where(SmartFolder.preset == SHARED_WITH_ME)))
    if not ids:
        return 0
    db.execute(delete(NoteListView).where(NoteListView.key.in_([view_key(folder_id) for folder_id in ids])))
    db.execute(delete(SmartFolder).where(SmartFolder.id.in_(ids)))
    return len(ids)


def seed_existing(db: Session) -> int:
    """Accounts from before smart folders get them once; accounts from before "Anhänge" was a preset get it once, at
    the end of their list. Whoever deleted one later does not get it again. The preset "Mit mir geteilt" goes
    (``drop_shared_with_me``). Gives how many accounts got any."""
    given: set[int] = set()
    dropped = drop_shared_with_me(db)
    if db.get(Setting, SEEDED) is None:
        have = select(SmartFolder.owner_id)
        ids = list(db.scalars(select(Account.id).where(Account.id.not_in(have))))
        for account_id in ids:
            db.execute(insert(SmartFolder), _preset_rows(account_id, seq=_number(db)))
        given.update(ids)
        db.add(Setting(key=SEEDED, value=True))
    if db.get(Setting, SEEDED_PLACES) is None:
        db.flush()
        for account_id in list(db.scalars(select(Account.id))):
            missing = _missing_places(db, account_id)
            if not missing:
                continue
            last = db.scalar(select(func.max(SmartFolder.position)).where(SmartFolder.owner_id == account_id))
            start = (last + 1) if last is not None else 0
            db.execute(insert(SmartFolder), _preset_rows(account_id, tuple(missing), start, seq=_number(db)))
            given.add(account_id)
        db.add(Setting(key=SEEDED_PLACES, value=True))
    if db.get(Setting, SEEDED_ICONS) is None:
        # The presets from before symbols got the filter with the new column: those that stand for an entry of the
        # sidebar get that entry's symbol, once; one the member chose since is left alone.
        for preset, icon in PRESET_ICONS.items():
            if icon != DEFAULT_ICON:
                db.execute(sql_update(SmartFolder).where(SmartFolder.preset == preset, SmartFolder.icon == DEFAULT_ICON)
                           .values(icon=icon))
        db.add(Setting(key=SEEDED_ICONS, value=True))
    if db.get(Setting, SEEDED_KEYS) is None:
        # Presets from before kept the key ``preset:<name>``, which a name of one's own could reach.
        db.execute(sql_update(SmartFolder).where(SmartFolder.preset != "", SmartFolder.name == "",
                                                 SmartFolder.name_key.like("preset:%"))
                   .values(name_key=PRESET_KEY_MARK + SmartFolder.name_key))
        db.add(Setting(key=SEEDED_KEYS, value=True))
    try:
        db.commit()
    except IntegrityError:
        # A second start at the same moment did it.
        db.rollback()
        return 0
    if given:
        logger.info("Smart folders given to accounts=%s", len(given))
    if dropped:
        logger.info("Preset shared_with_me removed smart=%s", dropped)
    return len(given)
