"""The symbols a folder (NOTES-4 AC-10), a smart folder or a note (NOTES-3 AC-18) can carry, in the order the picker
shows them: the catalogue of the kit (ui 1.6.0, 272 since ui 1.7.0, ``frontend/src/vendor/nexui/symbolCatalogue.ts``),
stored as lucide names (``list-checks``, ``book-open``). A test compares the two lists.

Before 1.5.0 nexnotes stored short names of its own (``checklist``, ``book`` for the open book, ``book-closed``); 89 of
them differ from the lucide name, two (``book``, ``phone``) are lucide names that draw something else. ``migrate`` moves
the stored names once. The published iPhone app still speaks the short names: ``/api/app/1`` translates both ways for an
app that does not say ``X-Nex-Symbols: lucide`` (``speaks_old``, set by ``SymbolNamesMiddleware``).

ui 1.7.0 added twelve symbols the short names never had; they reach that app under their lucide name. One of them,
``key`` (the classic key), is the short name of the round key (``key-round``): that app draws it as the round key, and a
``key`` it sends is always its round key, the only key it can choose."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from contextvars import ContextVar
from typing import Annotated, Any

from pydantic import AfterValidator
from sqlalchemy import Engine, case, column, func, inspect, select, table, text, update

logger = logging.getLogger(__name__)

SYMBOLS: tuple[str, ...] = (
    "list", "list-checks", "circle-check", "star", "heart", "bookmark", "flag", "bell", "inbox", "folder",
    "archive", "archive-x", "tag", "pin", "lightbulb", "lock", "key-round", "key", "search", "funnel", "target",
    "sparkles", "zap", "infinity", "puzzle", "gem", "crown", "shield", "link", "paperclip", "trash-2", "recycle",
    "info", "circle-help", "triangle-alert", "download", "upload", "send", "calendar-check", "house", "sofa",
    "bed-double", "bath", "shower-head", "toilet", "washing-machine", "refrigerator", "lamp", "spray-can", "hammer",
    "wrench", "paintbrush", "plug", "thermometer", "flame", "door-open", "package", "mail", "shirt", "scissors",
    "armchair", "fan", "blinds", "heater", "air-vent", "warehouse", "shopping-cart", "shopping-basket",
    "shopping-bag", "store", "receipt", "barcode", "truck", "chef-hat", "utensils", "coffee", "cooking-pot",
    "carrot", "apple", "fish", "wine", "beer", "cup-soda", "glass-water", "popcorn", "microwave", "briefcase",
    "layout-dashboard", "building-2", "file-text", "clipboard", "pen", "notebook-pen", "notepad-text", "printer",
    "chart-column", "chart-pie", "phone", "message-circle", "megaphone", "signature", "id-card", "landmark",
    "calculator", "presentation", "kanban", "scale", "graduation-cap", "book", "library-big", "backpack",
    "pencil-ruler", "brain", "languages", "flask-conical", "test-tube-diagonal", "atom", "glasses", "binoculars",
    "notebook", "book-open", "book-dashed", "users", "user", "users-round", "baby", "smile", "contact", "hand",
    "thumbs-up", "user-plus", "pill", "stethoscope", "hospital", "syringe", "heart-pulse", "bandage", "eye", "ear",
    "activity", "dumbbell", "footprints", "bike", "volleyball", "trophy", "medal", "mountain", "tent", "goal",
    "music", "headphones", "guitar", "mic", "gamepad-2", "dices", "film", "play", "tv", "ticket", "camera", "image",
    "palette", "drama", "newspaper", "clapperboard", "piano", "disc-3", "car", "plane", "train-front", "bus",
    "ship", "sailboat", "fuel", "square-parking", "map", "map-pin", "compass", "luggage", "globe", "tree-palm",
    "route", "tram-front", "car-taxi-front", "plug-zap", "signpost", "hotel", "leaf", "tree-pine", "flower", "sun",
    "moon", "cloud", "cloud-rain", "snowflake", "wind", "umbrella", "droplet", "earth", "rainbow", "waves", "bug",
    "sunrise", "sunset", "cloud-sun", "cloud-lightning", "tornado", "paw-print", "dog", "cat", "bird", "rabbit",
    "turtle", "laptop", "monitor", "smartphone", "tablet", "watch", "keyboard", "mouse", "wifi", "server", "cpu",
    "battery-full", "code", "code-xml", "terminal", "database", "database-backup", "settings", "speaker", "qr-code",
    "scan", "radio", "router", "network", "hard-drive", "git-branch", "banknote", "credit-card", "wallet", "euro",
    "trending-up", "percent", "dollar-sign", "bitcoin", "trending-down", "calendar", "clock", "alarm-clock",
    "timer", "hourglass", "history", "repeat", "cake", "party-popper", "gift", "circle", "square", "triangle",
    "hexagon", "plus", "hash", "at-sign", "pentagon", "octagon", "arrow-right", "arrow-up", "refresh-cw", "x",
    "minus", "equal",
)

#: The short names of before 1.5.0 that are not the lucide name, and the lucide name each became (the kit's
#: ``symbolFromAppName(name, 'nexnotes')``); every other short name is its lucide name.
OLD_NAMES: dict[str, str] = {
    "aircon": "air-vent", "alarm": "alarm-clock", "arrowright": "arrow-right", "arrowup": "arrow-up", "at":
    "at-sign", "authority": "landmark", "bag": "shopping-bag", "ball": "volleyball", "basket": "shopping-basket",
    "battery": "battery-full", "beach": "tree-palm", "bed": "bed-double", "bolt": "zap", "book": "book-open",
    "book-closed": "book", "books": "library-big", "branch": "git-branch", "call": "phone", "card": "credit-card",
    "charging": "plug-zap", "chart": "chart-column", "chat": "message-circle", "check": "circle-check", "checklist":
    "list-checks", "chip": "cpu", "clapper": "clapperboard", "cleaning": "spray-can", "computer": "laptop",
    "cooking": "cooking-pot", "cross": "x", "deadline": "calendar-check", "decline": "trending-down", "desktop":
    "monitor", "dice": "dices", "disc": "disc-3", "doctor": "stethoscope", "document": "file-text", "dollar":
    "dollar-sign", "door": "door-open", "drive": "hard-drive", "drop": "droplet", "family": "users-round", "filter":
    "funnel", "food": "utensils", "fridge": "refrigerator", "game": "gamepad-2", "garage": "warehouse", "growth":
    "trending-up", "health": "pill", "id": "id-card", "invite": "user-plus", "key": "key-round", "lab":
    "flask-conical", "location": "map-pin", "money": "banknote", "note": "notebook-pen", "office": "building-2",
    "paint": "paintbrush", "parking": "square-parking", "partlysunny": "cloud-sun", "party": "cake", "people":
    "users", "person": "user", "phone": "smartphone", "pie": "chart-pie", "popper": "party-popper", "pulse":
    "heart-pulse", "qr": "qr-code", "question": "circle-help", "rain": "cloud-rain", "refresh": "refresh-cw",
    "ruler": "pencil-ruler", "run": "footprints", "shower": "shower-head", "snow": "snowflake", "storm":
    "cloud-lightning", "suitcase": "luggage", "takeaway": "cup-soda", "taxi": "car-taxi-front", "theater": "drama",
    "thumbsup": "thumbs-up", "tools": "hammer", "train": "train-front", "tram": "tram-front", "trash": "trash-2",
    "tree": "tree-pine", "warning": "triangle-alert", "washer": "washing-machine", "water": "glass-water",
}

#: The other way, for the app that still speaks the short names.
TO_OLD: dict[str, str] = {new: old for old, new in OLD_NAMES.items()}

#: The setting that says the stored names are lucide names (written by ``migrate``, once).
MIGRATED = "symbol_names"
LUCIDE = "lucide"
#: The tables whose column ``icon`` holds a symbol.
TABLES = ("notes", "folders", "smart_folders")

#: The header with which an app says it speaks lucide names (``hello.features`` names ``lucide_symbols``).
HEADER = "x-nex-symbols"
#: True while a call of an app that speaks the short names is answered (``/api/app/1`` without ``HEADER``).
speaks_old: ContextVar[bool] = ContextVar("speaks_old", default=False)


def from_old(name: str) -> str:
    """The lucide name of a short name of before 1.5.0 (one that was never different stays as it is)."""
    return OLD_NAMES.get(name, name)


def to_old(name: str) -> str:
    """The short name of before 1.5.0 for a lucide name, for the app that still speaks them."""
    return TO_OLD.get(name, name)


def from_app(name: str | None) -> str | None:
    """A symbol as an app sends it: translated when it speaks the short names, else as it came."""
    if name is None or not speaks_old.get():
        return name
    return from_old(name)


#: The type of a symbol in a body of ``/api/app/1``: what an app of the short names sends arrives as the lucide name.
AppIcon = Annotated[str, AfterValidator(from_app)]
AppIconOrNone = Annotated[str | None, AfterValidator(from_app)]


def old_names_out(value: Any) -> Any:
    """Every ``icon`` in an answer as the app of the short names knows it (nested in lists and objects)."""
    if isinstance(value, dict):
        return {key: (to_old(item) if key == "icon" and isinstance(item, str) else old_names_out(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [old_names_out(item) for item in value]
    return value


def migrate(engine: Engine, backup: Callable[[], Any] | None = None) -> int:
    """1.5.0: the stored symbols become lucide names, once (``MIGRATED``). A database with a name to rename is backed
    up first (``backup``, the update kind of the backups); a new one is only marked. Answers how many rows changed.
    A restored backup of an older version has no mark and is moved at the start that swaps it in."""
    inspector = inspect(engine)
    if not inspector.has_table("settings"):
        return 0
    with engine.connect() as connection:
        done = connection.execute(text("SELECT 1 FROM settings WHERE key = :key"), {"key": MIGRATED}).first()
    if done is not None:
        return 0
    tables = [table(name, column("icon")) for name in TABLES if inspector.has_table(name)]
    with engine.connect() as connection:
        due = sum(connection.execute(select(func.count()).select_from(rows).where(rows.c.icon.in_(OLD_NAMES)))
                  .scalar_one() for rows in tables)
    if due and backup is not None:
        # The way back if the renaming goes wrong: the whole state before it.
        backup()
    changed = 0
    with engine.begin() as connection:
        for rows in tables:
            # One statement per table: each name is read once, so ``book`` (the open book) and ``book-closed`` (now
            # ``book``) cannot run into each other.
            moved = connection.execute(update(rows).where(rows.c.icon.in_(OLD_NAMES))
                                       .values(icon=case(OLD_NAMES, value=rows.c.icon)))
            changed += moved.rowcount or 0
        connection.execute(text("INSERT INTO settings (key, value) VALUES (:key, :value)"),
                           {"key": MIGRATED, "value": json.dumps(LUCIDE)})
    if changed:
        logger.info("Symbols renamed to lucide names count=%s", changed)
    return changed

