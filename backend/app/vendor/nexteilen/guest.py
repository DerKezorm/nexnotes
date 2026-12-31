"""The guest link (decision 7): read without an account, only where the app switches it on for a kind of thing
(``Kind.guest``), and only while the operator allows guest links.

The token is 192 random bits (``secrets.token_urlsafe(24)``). The app keeps its hash (SHA-256, hex) to find it and the
token sealed with its key, so the owner can copy the same address again (a new one would end every guest's
subscription). It holds until revoked or until the chosen last day, counted on the clock of the one who chose it;
revoked and made again, the address is new. "New address" replaces a token that can no longer be read (a backup
restored with another key); until then the old address keeps working. What a guest sees is the app's (its page at
``AppConfig.guest_path``); ``find`` tells it whether a token holds. The link of a blocked owner rests (since 0.2.0,
nexmark D17): ``find`` answers None until the account is unblocked, then the same address holds again.

Since 0.2.0, where the kind offers them (decision of nexmark D14):

- **A password** (``Kind.guest_password``): set, changed and taken away with the link (``set_link(password=…)``),
  kept only as a hash (scrypt from the standard library, a salt of its own each time; never the password, never in an
  answer). The guest page asks ``needs_password`` and checks with ``check_password``: ``AppConfig.guest_attempts``
  wrong ones in a row lock the link for ``guest_lock_minutes`` (also for the right one), per link and, given the
  sender's address, per sender across links (six times as many). A right one gives a ``Pass``: a mark signed with the
  password's hash for the guest's browser (a cookie), good for ``guest_pass_days``; ``admitted`` checks it. A new
  password, a revoked link or a new address end every mark. The counts live in the process (one worker, like the
  brake of ``konten``); a restart forgets them.
- **Switches of the link** (``Kind.guest_options``, nexmark "show notes"): one set per link, defaults when it is made;
  ``options_of`` tells the guest page.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from .config import AppConfig, Kind, current
from .errors import ShareError
from .model import GuestLink, Store, Thing, ThingId, Viewer
from .rules import _managed, guest_offered, option_views, wanted_of

#: The longest password a link takes (the hash takes any length; this keeps a request small).
PASSWORD_MAX = 200
#: Leaves the password of a link as it is (``set_link``'s default).
KEEP: Any = object()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _now() -> datetime:
    return datetime.now(UTC)


def holds(link: GuestLink, now: datetime | None = None) -> bool:
    return link.expires_at is None or (now or _now()) < link.expires_at


def view(store: Store, config: AppConfig, thing: Thing, kind: Kind) -> dict[str, Any]:
    """The part "Link for guests" of the dialog: whether the thing may have one (``offered``), whether the operator
    allows them (``allowed``), and the link (``url``, ``feed`` for programs or None, ``since``, ``expires_on``,
    ``readable``) or None."""
    offered = guest_offered(thing, kind)
    allowed = offered and store.guest_links_allowed()
    link = store.guest_link(kind.name, thing.id) if offered else None
    shown = None
    if link is not None:
        token = store.unseal(link.sealed)
        base = store.base_url().rstrip("/")
        feed = config.guest_feed(kind.name, token) if token else None
        shown = {
            "url": f"{base}{config.guest_path(kind.name, token)}" if token else None,
            "feed": f"{base}{feed}" if feed else None,
            "since": _iso(link.since),
            "expires_on": link.expires_on or None,
            "readable": bool(token),
            "holds": allowed and holds(link),
            # Since 0.2.0: whether it has a password (never the hash), and its switches.
            "has_password": bool(link.password_hash),
            "options": options_of(kind, link),
        }
    # Since 0.2.0: whether a link of this kind may have a password, and its switches (both empty where it has none).
    return {"offered": offered, "allowed": allowed, "password": offered and kind.guest_password,
            "options": option_views(kind.guest_options) if offered else [], "link": shown}


def options_of(kind: Kind, link: GuestLink | None) -> dict[str, bool]:
    """Every switch of the kind's guest link as this link has it (a switch it does not name: its default); empty for a
    kind without (since 0.2.0)."""
    held = link.options if link is not None else {}
    return {option.key: bool(held.get(option.key, option.default)) for option in kind.guest_options}


def _guestable(store: Store, viewer: Viewer, kind: str, thing_id: ThingId, config: AppConfig) -> tuple[Thing, Kind]:
    thing, found_kind = _managed(store, config, kind, thing_id, viewer)
    if not guest_offered(thing, found_kind):
        raise ShareError("share_guest_not_offered", "This has no link for guests.")
    return thing, found_kind


def _expiry(store: Store, viewer: Viewer, expires_on: str | None) -> tuple[datetime | None, str]:
    """The chosen last day as the first instant it no longer holds; a day before today is refused."""
    if not expires_on:
        return None, ""
    try:
        day = date.fromisoformat(expires_on)
    except ValueError:
        raise ShareError("share_date_invalid", "This date does not exist.", field="expires_on") from None
    zone = store.time_zone(viewer.id)
    if day < _now().astimezone(zone).date():
        raise ShareError("share_date_past", "Choose a day from today on.", field="expires_on")
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=zone)
    return end, day.isoformat()


def _password(kind: Kind, given: Any) -> str | None:
    """The hash of a new password (None: take it away; ``KEEP`` stays ``KEEP``), refused where the kind has none or the
    password is empty or too long (nexmark MARK-12 EC-8)."""
    if given is KEEP or given is None:
        return given
    if not kind.guest_password:
        raise ShareError("share_password_invalid", "This link takes no password.", field="password")
    if not isinstance(given, str) or not given.strip() or len(given) > PASSWORD_MAX:
        raise ShareError("share_password_invalid", "Choose a password.", field="password")
    return hash_password(given)


def set_link(store: Store, viewer: Viewer, kind: str, thing_id: ThingId, expires_on: str | None,
             config: AppConfig | None = None, *, password: Any = KEEP,
             options: Mapping[str, object] | None = None) -> None:
    """Makes the guest link, or changes its last day; the same request twice keeps one link and its address.

    Since 0.2.0: ``password`` a new password, None to take it away, ``KEEP`` (left out) to leave it; ``options`` the
    switches of the link to set (those not named stay, a new link starts with the defaults). Only where the kind offers
    them: else ``share_password_invalid`` or ``share_option_invalid`` (None for the password changes nothing)."""
    config = config or current()
    thing, found_kind = _guestable(store, viewer, kind, thing_id, config)
    if not store.guest_links_allowed():
        raise ShareError("share_guest_off", "The operator switched links for guests off.")
    expires_at, shown = _expiry(store, viewer, expires_on)
    hashed = _password(found_kind, password)
    given = wanted_of(found_kind.guest_options, options)
    link = store.guest_link(found_kind.name, thing.id)
    if link is None:
        token = secrets.token_urlsafe(24)
        link = GuestLink(token_hash=token_hash(token), sealed=store.seal(token), since=_now(), by=viewer.id)
    changed = replace(link, expires_at=expires_at, expires_on=shown)
    if hashed is not KEEP:
        changed = replace(changed, password_hash=hashed or "")
    if found_kind.guest_options:
        changed = replace(changed, options={**options_of(found_kind, link), **given})
    store.save_guest_link(found_kind.name, thing.id, changed)


def revoke(store: Store, viewer: Viewer, kind: str, thing_id: ThingId, config: AppConfig | None = None) -> None:
    """The address stops at once, for the page and every subscription; revoked while the operator switched links off
    too (nothing to keep)."""
    config = config or current()
    thing, found_kind = _guestable(store, viewer, kind, thing_id, config)
    store.remove_guest_link(found_kind.name, thing.id)


def drop(store: Store, kind: str, thing_id: ThingId) -> bool:
    """The link of a thing ends, without asking who may (since 0.2.0): for the app's own steps, when it puts the thing
    into the trash (nexmark D18: back from the trash, the old address stays dead) or lets it go without a handover
    (``handover.let_go``). True when there was one."""
    if store.guest_link(kind, thing_id) is None:
        return False
    store.remove_guest_link(kind, thing_id)
    return True


def renew(store: Store, viewer: Viewer, kind: str, thing_id: ThingId, config: AppConfig | None = None) -> None:
    """A new address for a link whose token can no longer be read; the last day stays."""
    config = config or current()
    thing, found_kind = _guestable(store, viewer, kind, thing_id, config)
    link = store.guest_link(found_kind.name, thing.id)
    if link is None:
        raise ShareError("share_not_found", "Not found.")
    token = secrets.token_urlsafe(24)
    renewed = replace(link, token_hash=token_hash(token), sealed=store.seal(token))
    store.save_guest_link(found_kind.name, thing.id, renewed)


def find(store: Store, token: str, config: AppConfig | None = None) -> tuple[Thing, GuestLink] | None:
    """The thing behind a guest's token while the link holds: the operator allows links, its kind and the thing may
    have one, not revoked, not run out, the thing there (not in the trash). Unknown, revoked, run out and switched
    off all answer None alike, so a guest learns nothing about the thing."""
    config = config or current()
    if not token or len(token) > 100 or not store.guest_links_allowed():
        return None
    found = store.guest_link_by_hash(token_hash(token))
    if found is None:
        return None
    kind_name, thing_id, link = found
    kind = config.kind(kind_name)
    if kind is None or not holds(link):
        return None
    thing = store.thing(kind_name, thing_id)
    if thing is None or not guest_offered(thing, kind):
        return None
    if thing.owner is not None:
        # A deleted owner's link is gone, a blocked owner's rests until it is unblocked (since 0.2.0, nexmark D17).
        owner = store.person(thing.owner)
        if owner is None or owner.blocked:
            return None
    return thing, link


# --- The password of a link (since 0.2.0) ---------------------------------------------------------------------------

#: scrypt as the standard library has it: 16 MiB and some 50 ms a hash; a few at once at most, so that a crowd of
#: guesses cannot take a small server's memory.
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}
_HASHING = threading.BoundedSemaphore(4)


def _scrypt(text: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _HASHING:
        return hashlib.scrypt(text.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    """``scrypt$n$r$p$salt$hash``: the password never leaves the module, only this."""
    salt = secrets.token_bytes(16)
    n, r, p = _SCRYPT["n"], _SCRYPT["r"], _SCRYPT["p"]
    return f"scrypt${n}${r}${p}${_b64(salt)}${_b64(_scrypt(password, salt, n, r, p))}"


def verify_password(password: str, hashed: str) -> bool:
    try:
        name, n, r, p, salt, digest = hashed.split("$")
        if name != "scrypt":
            return False
        found = _scrypt(password, _unb64(salt), int(n), int(r), int(p))
        return hmac.compare_digest(found, _unb64(digest))
    except (ValueError, TypeError):
        return False


def needs_password(link: GuestLink) -> bool:
    """Whether the guest page asks for a password before it shows anything."""
    return bool(link.password_hash)


@dataclass(frozen=True)
class Pass:
    """What a right password gives the guest's browser: ``mark`` to keep (a cookie for the guest page, never in an
    address) until ``expires_at``; ``admitted`` takes it back. "" for a link without a password."""

    mark: str
    expires_at: datetime | None


def _signature(link: GuestLink, until: int) -> str:
    message = f"nexteilen-guest:{link.token_hash}:{until}".encode()
    return hmac.new(link.password_hash.encode("utf-8"), message, hashlib.sha256).hexdigest()


def admitted(link: GuestLink, mark: str | None, now: datetime | None = None) -> bool:
    """Whether the guest may see the link without giving the password again: no password, or a mark of this link and
    this password that has not run out. A new password, a new address and a revoked link end every mark."""
    if not link.password_hash:
        return True
    if not mark or len(mark) > 100 or "." not in mark:
        return False
    until, _, signature = mark.partition(".")
    if not until.isdigit() or int(until) <= int((now or _now()).timestamp()):
        return False
    return hmac.compare_digest(signature, _signature(link, int(until)))


@dataclass
class _Count:
    fails: int = 0
    last: datetime | None = None
    locked: datetime | None = None


_counts: dict[str, _Count] = {}
_counting = threading.Lock()
#: Above this many keys the counts forget those that no longer matter.
_COUNTS_MAX = 10_000


def _keys(link: GuestLink, sender: str) -> list[tuple[str, int]]:
    config = current()
    keys = [(f"link:{link.token_hash}", config.guest_attempts)]
    if sender:
        keys.append((f"sender:{sender}", config.guest_attempts * 6))
    return keys


def _sweep(now: datetime, window: timedelta) -> None:
    if len(_counts) <= _COUNTS_MAX:
        return
    for key in [key for key, count in _counts.items()
                if max(filter(None, (count.last, count.locked)), default=now) < now - window]:
        del _counts[key]


def locked_until(link: GuestLink, sender: str = "", now: datetime | None = None) -> datetime | None:
    """Until when the link takes no password (for this sender), None while it takes one: the guest page says it
    before anybody types (nexmark MARK-12 EC-1 "Wieder möglich um …")."""
    moment = now or _now()
    with _counting:
        found = [count.locked for key, _ in _keys(link, sender) if (count := _counts.get(key)) is not None
                 and count.locked is not None and count.locked > moment]
    return max(found) if found else None


def check_password(link: GuestLink, password: object, *, sender: str = "", now: datetime | None = None) -> Pass:
    """The guest's password against the link's. Right: a ``Pass`` (and the counts start again). Wrong:
    ``share_password_wrong``; the ``AppConfig.guest_attempts``-th wrong one in a row locks the link for
    ``guest_lock_minutes``: ``share_password_locked`` with ``until``, also for a right password meanwhile. ``sender``
    the guest's address as the app sees it (behind its trusted proxy), "" for none."""
    config = current()
    moment = now or _now()
    window = timedelta(minutes=config.guest_lock_minutes)
    until = locked_until(link, sender, moment)
    if until is not None:
        raise ShareError("share_password_locked", "Too many wrong passwords. Try again later.", field="password",
                         until=until)
    if not link.password_hash:
        return Pass(mark="", expires_at=None)
    text = password if isinstance(password, str) else ""
    if text and len(text) <= PASSWORD_MAX and verify_password(text, link.password_hash):
        with _counting:
            for key, _ in _keys(link, sender):
                _counts.pop(key, None)
        expires = moment + timedelta(days=config.guest_pass_days)
        stamp = int(expires.timestamp())
        return Pass(mark=f"{stamp}.{_signature(link, stamp)}", expires_at=datetime.fromtimestamp(stamp, UTC))
    locked: datetime | None = None
    with _counting:
        _sweep(moment, window)
        for key, limit in _keys(link, sender):
            count = _counts.setdefault(key, _Count())
            if count.last is not None and moment - count.last > window:
                count.fails = 0
            count.fails += 1
            count.last = moment
            if count.fails >= limit:
                count.fails = 0
                count.locked = moment + window
                locked = max(locked or count.locked, count.locked)
    if locked is not None:
        raise ShareError("share_password_locked", "Too many wrong passwords. Try again later.", field="password",
                         until=locked)
    raise ShareError("share_password_wrong", "The password is not right.", field="password")


def forget_attempts() -> None:
    """Forget every count of wrong passwords (for tests)."""
    with _counting:
        _counts.clear()
