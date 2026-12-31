"""When an account is deleted, what it shares goes to somebody who has it (since 0.2.0, decision of nexmark D17):

- **Shared** things the account owns (a share with an account that still exists): the dialog that deletes the account
  asks, per thing, who takes it over, one of the people it is shared with and not blocked (``plan``, ``view``). The
  chosen person becomes the owner; its own share ends, every other share and the guest link stay (MARK-10 EC-2,
  MARK-12 EC-15), ``hand_over``.
- **Without a choice** the app puts the thing into the trash and its guest link ends at once (``let_go``): back from
  the trash, the old address stays dead (D18).
- **Not shared** things go with the account (a guest link alone does not make a thing shared: it ends with it); the
  module names them (``Outcome.delete``).
- **A blocked account keeps everything**; only its guest links rest (``guest.find``).

The module decides and checks; the app does it in its own deletion of the account, in the same transaction: it asks
``apply`` with the choices of the dialog (``read_choices`` reads them as the page's ``HandoverQuestion`` sends them),
then trashes and deletes what the outcome names, and commits. Things without an owner (a space) are not the account's
to hand over: it simply leaves them with the account. The store needs ``owned`` and ``set_owner`` (``OwnerStore``); a
store without them works for everything else as before.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from . import guest
from .config import AppConfig, current
from .errors import ShareError
from .model import AccountId, Change, Person, Store, Thing, ThingId
from .rules import _person_view, _same


@dataclass(frozen=True)
class Handover:
    """A shared thing of the account: ``people`` who may take it over (those it is shared with and not blocked, by
    name; may be empty: then only the trash is left), ``guest`` whether it has a guest link."""

    thing: Thing
    people: tuple[Person, ...]
    guest: bool


@dataclass(frozen=True)
class Outcome:
    """What ``apply`` did and leaves to the app: ``handed`` (kind, id, new owner) done; ``trash`` (kind, id) for the
    app to put into its trash, their guest links already ended; ``delete`` (kind, id) not shared, to go with the
    account."""

    handed: list[tuple[str, ThingId, AccountId]] = field(default_factory=list)
    trash: list[tuple[str, ThingId]] = field(default_factory=list)
    delete: list[tuple[str, ThingId]] = field(default_factory=list)


def _owned(store: Store, account: AccountId) -> list[Thing]:
    ask = getattr(store, "owned", None)
    if ask is None:
        raise RuntimeError("the app's store does not name the things of an account (Store.owned, since 0.2.0)")
    found: list[Thing] = ask(account)
    return [thing for thing in found if thing.owner is not None and _same(thing.owner, account)]


def _known(config: AppConfig, thing: Thing) -> bool:
    return config.kind(thing.kind) is not None


def _shared_with(store: Store, thing: Thing) -> list[Person]:
    """Everybody the thing is shared with whose account still exists (blocked ones too: they still hold it)."""
    people = []
    for share in store.shares(thing.kind, thing.id):
        person = store.person(share.account)
        if person is not None and not _same(person.id, thing.owner):
            people.append(person)
    return people


def plan(store: Store, account: AccountId, config: AppConfig | None = None) -> list[Handover]:
    """Every shared thing the account owns, with who may take it over; by kind and name."""
    config = config or current()
    found = []
    for thing in _owned(store, account):
        if not _known(config, thing):
            continue
        people = _shared_with(store, thing)
        if not people:
            continue
        open_ = sorted((person for person in people if not person.blocked), key=lambda person: (
            person.name.casefold(), str(person.id)))
        found.append(Handover(thing=thing, people=tuple(open_), guest=store.guest_link(thing.kind, thing.id)
                              is not None))
    found.sort(key=lambda item: (item.thing.kind, item.thing.name.casefold(), str(item.thing.id)))
    return found


def view(store: Store, account: AccountId, config: AppConfig | None = None) -> dict[str, Any]:
    """The question of the dialog: ``{"things": [{"kind", "id", "name", "people": [Person], "guest"}]}`` (people
    without addresses, as everywhere)."""
    return {"things": [{"kind": item.thing.kind, "id": item.thing.id, "name": item.thing.name,
                        "people": [_person_view(person) for person in item.people], "guest": item.guest}
                       for item in plan(store, account, config)]}


def hand_over(store: Store, kind: str, thing_id: ThingId, to: AccountId, config: AppConfig | None = None) -> None:
    """``to`` becomes the owner of the thing: it must hold a share on it and not be blocked
    (``share_handover_invalid``). Its share ends with it (``Store.set_owner``); the others and the guest link stay."""
    config = config or current()
    thing = store.thing(kind, thing_id)
    if thing is None or thing.owner is None or not _known(config, thing):
        raise ShareError("share_handover_invalid", "This cannot be handed over.", field="handover")
    held = next((share for share in store.shares(kind, thing_id) if _same(share.account, to)), None)
    person = store.person(to)
    if held is None or person is None or person.blocked or _same(to, thing.owner):
        raise ShareError("share_handover_invalid", "This person cannot take it over.", field="handover")
    move = getattr(store, "set_owner", None)
    if move is None:
        raise RuntimeError("the app's store cannot hand things over (Store.set_owner, since 0.2.0)")
    move(kind, thing.id, person.id, Change(by=thing.owner, before=held.level))


def let_go(store: Store, kind: str, thing_id: ThingId) -> None:
    """A shared thing nobody takes over: its guest link ends now; the app puts the thing into its trash."""
    guest.drop(store, kind, thing_id)


def _key(kind: str, thing_id: ThingId) -> tuple[str, str]:
    return kind, str(thing_id)


def read_choices(given: Mapping[str, object], config: AppConfig | None = None) -> dict[tuple[str, Any], Any]:
    """The choices as the page sends them (``HandoverChoices``: ``{"list:12": "3", "list:14": ""}``, the key
    ``kind:id``, the value the id of who takes it over, "" or null for the trash), in the form ``apply`` takes;
    ``share_handover_invalid`` for another form."""
    config = config or current()
    found: dict[tuple[str, Any], Any] = {}
    for key, to in given.items():
        kind_name, _, text = str(key).partition(":")
        kind = config.kind(kind_name)
        if kind is None or not text or (to is not None and not isinstance(to, str | int)):
            raise ShareError("share_handover_invalid", "This choice cannot be read.", field="handover")
        try:
            thing_id = kind.thing_id(text)
            account = config.account_id(str(to)) if to not in (None, "") else None
        except (TypeError, ValueError):
            raise ShareError("share_handover_invalid", "This choice cannot be read.", field="handover") from None
        found[(kind.name, thing_id)] = account
    return found


def apply(store: Store, account: AccountId, choices: Mapping[tuple[str, Any], AccountId | None],
          config: AppConfig | None = None) -> Outcome:
    """Carries out the dialog's choices for the account about to be deleted: ``choices`` maps (kind, id) of a shared
    thing to who takes it over, or None (the trash); a thing it does not name goes to the trash too. Every choice is
    checked before anything changes (``share_handover_invalid`` for a thing that is not the account's shared one or a
    person who may not take it). The module never commits."""
    config = config or current()
    shared = plan(store, account, config)
    by_key = {_key(item.thing.kind, item.thing.id): item for item in shared}
    chosen: dict[tuple[str, str], AccountId | None] = {}
    for (kind, thing_id), to in choices.items():
        key = _key(kind, thing_id)
        item = by_key.get(key)
        if item is None:
            raise ShareError("share_handover_invalid", "This is not shared by this account.", field="handover")
        if to is not None and not any(_same(person.id, to) for person in item.people):
            raise ShareError("share_handover_invalid", "This person cannot take it over.", field="handover")
        chosen[key] = to
    outcome = Outcome()
    for item in shared:
        to = chosen.get(_key(item.thing.kind, item.thing.id))
        if to is None:
            let_go(store, item.thing.kind, item.thing.id)
            outcome.trash.append((item.thing.kind, item.thing.id))
        else:
            hand_over(store, item.thing.kind, item.thing.id, to, config)
            outcome.handed.append((item.thing.kind, item.thing.id, to))
    shared_keys = set(by_key)
    for thing in _owned(store, account):
        if _known(config, thing) and _key(thing.kind, thing.id) not in shared_keys:
            # A link for guests alone makes nothing shared with a person: it goes with the thing.
            guest.drop(store, thing.kind, thing.id)
            outcome.delete.append((thing.kind, thing.id))
    return outcome
