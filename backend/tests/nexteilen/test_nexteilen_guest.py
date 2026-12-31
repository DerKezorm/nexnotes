"""The guest link since 0.2.0 (decisions of nexmark D14 and D17, plan "Teilen – Modul"): a blocked owner's link rests;
where the app's kind offers them, a password with a lock after wrong ones and a mark for the guest's browser, and
switches of the link. Each part runs only where the app has it (its ``Kind``), else it is skipped; an app without them
answers as before. Copied unchanged into every app."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from teilen_contract import code, package, path


def _kind(app: Any, kind: str) -> Any:
    found = package(app).current().kind(kind)
    assert found is not None, kind
    return found


def _guest(app: Any) -> tuple[str, Any]:
    found = app.guest_thing()
    if found is None:
        pytest.skip("the app has no guest links")
    return found


def _put(app: Any, owner: Any, kind: str, thing_id: Any, **body: Any) -> Any:
    return owner.put(path(app.prefix, kind, thing_id, "/guest-link"), json={"expires_on": None, **body})


@pytest.fixture
def clock(app: Any) -> Iterator[list[timedelta]]:
    """Moves the module's clock ahead (``clock[0]``), and starts every test with no wrong passwords counted."""
    guest = package(app).guest
    real = guest._now
    shift = [timedelta()]
    guest.forget_attempts()
    guest._now = lambda: real() + shift[0]
    try:
        yield shift
    finally:
        guest._now = real
        guest.forget_attempts()


# --- A blocked owner (D17) ------------------------------------------------------------------------------------------


def test_the_guest_link_of_a_blocked_owner_rests_and_holds_again_once_unblocked(app: Any, owner: Any) -> None:
    kind, thing_id = _guest(app)
    app.allow_guest_links(True)
    url = _put(app, owner, kind, thing_id).json()["guest"]["link"]["url"]
    assert app.guest_opens(url)
    app.block("owner")
    assert not app.guest_opens(url), "a blocked owner's link rests (D17)"
    try:
        app.unblock("owner")
    except NotImplementedError:
        return
    assert app.guest_opens(url), "unblocked, the same address holds again"


# --- The password (D14) ---------------------------------------------------------------------------------------------


def _with_password(app: Any) -> tuple[str, Any]:
    kind, thing_id = _guest(app)
    if not _kind(app, kind).guest_password:
        pytest.skip("the app's guest links have no password")
    app.allow_guest_links(True)
    return kind, thing_id


def test_a_link_without_password_answers_as_before(app: Any, owner: Any) -> None:
    kind, thing_id = _guest(app)
    app.allow_guest_links(True)
    answer = _put(app, owner, kind, thing_id).json()["guest"]
    assert answer["link"]["has_password"] is False
    assert answer["password"] is bool(_kind(app, kind).guest_password)
    if not _kind(app, kind).guest_password:
        refused = _put(app, owner, kind, thing_id, password="secret words")
        assert refused.status_code == 422 and code(refused) == "share_password_invalid"
        assert _put(app, owner, kind, thing_id, password=None).status_code == 200


def test_a_password_is_kept_as_a_hash_and_asked_by_the_guest_page(app: Any, owner: Any, clock: Any) -> None:
    kind, thing_id = _with_password(app)
    made = _put(app, owner, kind, thing_id, password="Plum tree 7")
    assert made.status_code == 200, made.text
    link = made.json()["guest"]["link"]
    assert link["has_password"] is True
    assert "Plum tree 7" not in made.text and "scrypt" not in made.text
    with app.store() as own:
        held = own.guest_link(kind, thing_id)
    assert held is not None and held.password_hash and "Plum tree 7" not in held.password_hash
    url = link["url"]
    assert app.guest_visit(url) == ("password", None)
    assert app.guest_visit(url, password="plum tree 7")[0] == "wrong"
    state, mark = app.guest_visit(url, password="Plum tree 7")
    assert state == "open" and mark
    assert app.guest_visit(url, mark=mark) == ("open", mark), "a right password holds in the guest's browser"
    # A change of the last day alone (a client of 0.1.5) keeps the password.
    kept = owner.put(path(app.prefix, kind, thing_id, "/guest-link"), json={"expires_on": "2999-12-31"})
    assert kept.status_code == 200 and kept.json()["guest"]["link"]["has_password"] is True
    assert app.guest_visit(url)[0] == "password"


def test_a_new_password_ends_every_mark_and_none_opens_the_link(app: Any, owner: Any, clock: Any) -> None:
    kind, thing_id = _with_password(app)
    url = _put(app, owner, kind, thing_id, password="first one").json()["guest"]["link"]["url"]
    _state, mark = app.guest_visit(url, password="first one")
    assert mark
    _put(app, owner, kind, thing_id, password="second one")
    assert app.guest_visit(url, mark=mark)[0] == "password", "a new password asks again (MARK-12 EC-14)"
    assert app.guest_visit(url, password="second one")[0] == "open"
    gone = _put(app, owner, kind, thing_id, password=None)
    assert gone.status_code == 200 and gone.json()["guest"]["link"]["has_password"] is False
    assert app.guest_visit(url)[0] == "open"


def test_an_empty_password_is_refused(app: Any, owner: Any) -> None:
    kind, thing_id = _with_password(app)
    for empty in ("", "   "):
        refused = _put(app, owner, kind, thing_id, password=empty)
        assert refused.status_code == 422 and code(refused) == "share_password_invalid", repr(empty)
    assert _sharing_link(app, owner, kind, thing_id) is None


def _sharing_link(app: Any, owner: Any, kind: str, thing_id: Any) -> Any:
    return owner.get(path(app.prefix, kind, thing_id)).json()["guest"]["link"]


def test_too_many_wrong_passwords_lock_the_link_for_a_while(app: Any, owner: Any, clock: Any) -> None:
    kind, thing_id = _with_password(app)
    config = package(app).current()
    url = _put(app, owner, kind, thing_id, password="right one").json()["guest"]["link"]["url"]
    for _ in range(config.guest_attempts - 1):
        assert app.guest_visit(url, password="wrong one")[0] == "wrong"
    assert app.guest_visit(url, password="wrong one")[0] == "locked"
    assert app.guest_visit(url, password="right one")[0] == "locked", "locked for the right one too"
    clock[0] = timedelta(minutes=config.guest_lock_minutes - 1)
    assert app.guest_visit(url, password="right one")[0] == "locked"
    clock[0] = timedelta(minutes=config.guest_lock_minutes, seconds=1)
    assert app.guest_visit(url, password="right one")[0] == "open"


def test_a_right_password_holds_for_the_days_of_the_app(app: Any, owner: Any, clock: Any) -> None:
    kind, thing_id = _with_password(app)
    days = package(app).current().guest_pass_days
    url = _put(app, owner, kind, thing_id, password="right one").json()["guest"]["link"]["url"]
    _state, mark = app.guest_visit(url, password="right one")
    clock[0] = timedelta(days=days - 1)
    assert app.guest_visit(url, mark=mark)[0] == "open"
    clock[0] = timedelta(days=days, minutes=1)
    assert app.guest_visit(url, mark=mark)[0] == "password"


def test_the_module_signs_the_mark_so_that_a_made_up_one_opens_nothing(app: Any, owner: Any) -> None:
    kind, thing_id = _with_password(app)
    url = _put(app, owner, kind, thing_id, password="right one").json()["guest"]["link"]["url"]
    later = int((datetime.now(UTC) + timedelta(days=3)).timestamp())
    for made_up in (f"{later}.{'0' * 64}", "x", f"{later}."):
        assert app.guest_visit(url, mark=made_up)[0] == "password", made_up


# --- Switches of the link (D14 "show notes") ------------------------------------------------------------------------


def test_the_switches_of_a_link_start_with_their_defaults_and_hold(app: Any, owner: Any) -> None:
    kind, thing_id = _guest(app)
    options = _kind(app, kind).guest_options
    if not options:
        pytest.skip("the app's guest links have no switches")
    app.allow_guest_links(True)
    made = _put(app, owner, kind, thing_id).json()["guest"]
    assert made["options"] == [{"key": option.key, "words": dict(option.words), "default": option.default}
                               for option in options]
    assert made["link"]["options"] == {option.key: option.default for option in options}
    url = made["link"]["url"]
    for option in options:
        assert app.guest_option_shows(url, option.key) is option.default, option.key
        flipped = _put(app, owner, kind, thing_id, options={option.key: not option.default})
        assert flipped.status_code == 200, flipped.text
        assert flipped.json()["guest"]["link"]["options"][option.key] is (not option.default)
        assert app.guest_option_shows(url, option.key) is (not option.default), option.key
    # A change of the last day alone keeps them.
    kept = _put(app, owner, kind, thing_id)
    assert kept.json()["guest"]["link"]["options"] == {option.key: not option.default for option in options}
    unknown = _put(app, owner, kind, thing_id, options={"no_such_switch": True})
    assert unknown.status_code == 422 and code(unknown) == "share_option_invalid"
