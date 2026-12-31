"""When an account is deleted, what it shares goes to somebody who has it (since 0.2.0, decision of nexmark D17, plan
"Teilen – Modul"): the question names every shared thing with who may take it over, never an address; the chosen
person becomes the owner and the guest link holds on; without a choice the guest link ends and the app trashes the
thing; what is not shared goes with the account. Only for an app that hands over (adapter ``hands_over``), else
skipped. Copied unchanged into every app."""

from __future__ import annotations

from typing import Any

import pytest
from teilen_contract import code, package, path


@pytest.fixture(autouse=True)
def _hands_over(app: Any) -> None:
    if not app.hands_over:
        pytest.skip("the app does not hand over what a deleted account shares")


def _share(app: Any, owner: Any, kind: str, thing_id: Any, role: str) -> None:
    level = owner.get(path(app.prefix, kind, thing_id)).json()["default_level"]
    response = owner.put(path(app.prefix, kind, thing_id, f"/people/{app.account_id(role)}"), json={"level": level})
    assert response.status_code == 200, response.text


def _owned(app: Any) -> tuple[str, Any]:
    """A new thing of the owner: one that may have a guest link where the app has them, else the contract's thing."""
    found = app.guest_thing()
    if found is not None:
        return found
    if not app.has_owner:
        pytest.skip("only things with an owner are handed over, and the app has no other")
    return app.thing()


def _things(app: Any) -> tuple[tuple[str, Any], tuple[str, Any], tuple[str, Any]]:
    """Three new things of the owner: to hand over, to trash, and one nobody shares."""
    return _owned(app), _owned(app), _owned(app)


def test_the_question_names_every_shared_thing_and_who_may_take_it(app: Any, owner: Any, friend: Any) -> None:
    (kind, handed), (other_kind, trashed), (alone_kind, alone) = _things(app)
    _share(app, owner, kind, handed, "friend")
    _share(app, owner, other_kind, trashed, "friend")
    _share(app, owner, other_kind, trashed, "other")
    app.block("other")
    me = app.account_id("owner")
    answer = owner.get(f"{app.prefix}/accounts/{me}/handover")
    assert answer.status_code == 200, answer.text
    found = {(row["kind"], str(row["id"])): [str(person["id"]) for person in row["people"]]
             for row in answer.json()["things"]}
    friend_id = str(app.account_id("friend"))
    assert found == {(kind, str(handed)): [friend_id], (other_kind, str(trashed)): [friend_id]}, (
        "shared things only, people who may take them over (no blocked one), the owner never")
    assert (alone_kind, str(alone)) not in found
    for role in ("owner", "friend", "other"):
        assert app.address(role).lower() not in answer.text.lower()
    refused = friend.get(f"{app.prefix}/accounts/{me}/handover")
    assert refused.status_code == 403 and code(refused) == "share_not_allowed"


def test_a_handover_makes_the_person_the_owner_and_the_rest_goes_its_way(app: Any, owner: Any) -> None:
    nexteilen = package(app)
    (kind, handed), (other_kind, trashed), (alone_kind, alone) = _things(app)
    url = lost = None
    if owner.get(path(app.prefix, kind, handed)).json()["guest"]["offered"]:
        app.allow_guest_links(True)
        url = owner.put(path(app.prefix, kind, handed, "/guest-link"), json={}).json()["guest"]["link"]["url"]
        lost = owner.put(path(app.prefix, other_kind, trashed, "/guest-link"), json={}).json()["guest"]["link"]["url"]
    _share(app, owner, kind, handed, "friend")
    _share(app, owner, kind, handed, "other")
    _share(app, owner, other_kind, trashed, "other")
    me, friend_id, other_id = (app.account_id(role) for role in ("owner", "friend", "other"))
    with app.store() as own:
        outcome = nexteilen.handover.apply(own, me, {(kind, handed): friend_id})
        own.commit()
    assert [(found_kind, str(found), str(to)) for found_kind, found, to in outcome.handed] == [
        (kind, str(handed), str(friend_id))]
    assert [(found_kind, str(found)) for found_kind, found in outcome.trash] == [(other_kind, str(trashed))]
    assert (alone_kind, str(alone)) in [(found_kind, str(found)) for found_kind, found in outcome.delete]
    with app.store() as own:
        thing = own.thing(kind, handed)
        assert thing is not None and str(thing.owner) == str(friend_id)
        assert nexteilen.level_of(own, kind, handed, friend_id) == "owner"
        assert nexteilen.level_of(own, kind, handed, other_id) is not None, "the other shares stay"
        assert all(str(share.account) != str(friend_id) for share in own.shares(kind, handed))
        if url is not None:
            assert own.guest_link(other_kind, trashed) is None, "without a choice the guest link ends"
    assert app.sees("friend", kind, handed)
    if url is not None and lost is not None:
        assert app.guest_opens(url), "the guest link holds on after a handover (MARK-12 EC-15)"
        assert not app.guest_opens(lost)


def test_a_handover_to_somebody_who_cannot_take_it_changes_nothing(app: Any, owner: Any) -> None:
    nexteilen = package(app)
    (kind, handed), (other_kind, trashed), _ = _things(app)
    _share(app, owner, kind, handed, "friend")
    _share(app, owner, other_kind, trashed, "other")
    app.block("other")
    me, friend_id, other_id = (app.account_id(role) for role in ("owner", "friend", "other"))
    for choices in ({(other_kind, trashed): other_id}, {(kind, handed): other_id}, {(other_kind, trashed): me},
                    {(kind, "999999999"): friend_id}):
        with app.store() as own, pytest.raises(nexteilen.ShareError) as refused:
            nexteilen.handover.apply(own, me, {(kind, handed): friend_id, **choices})
        assert refused.value.code == "share_handover_invalid", choices
    with app.store() as own:
        thing = own.thing(kind, handed)
        assert thing is not None and str(thing.owner) == str(me)
