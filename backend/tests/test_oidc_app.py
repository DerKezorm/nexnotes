"""nexnotes' own side of sign-in through providers, around the shared contract tests (``tests/nexoidc``): the
address a provider gives, the operator's account list and unlinking, the password switch, the attempt cookie of two
instances on one host, the log, invitations at a known link, the required second
factor, linking without a password and taking the address of a provider.
"""

from __future__ import annotations

import logging
import re
from email.message import EmailMessage
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import MEMBER, OPERATOR, SIGN_IN_OIDC, SIGN_IN_PASSWORD, Account, Invite, OidcLink, OidcProvider
from app.routers.auth import PENDING_COOKIE
from app.security import SESSION_COOKIE, hash_password, start_session
from app.services import accounts, oidc_store, settings_service
from app.services.post_store import PostStore
from app.vendor import nexpost

from . import oidc_helpers, test_mail_language
from .conftest import PASSWORD, make_account, sign_in
from .nexkonten.webauthn_device import Device
from .oidc_helpers import (
    ISSUER,
    FakeProvider,
    add_provider,
    come_back,
    configure,
    error_in,
    fresh_browser,
    link,
    location,
    sign_in_via_oidc,
    start,
)

provider = oidc_helpers.provider
sent = test_mail_language.sent

def _entries() -> list[OidcProvider]:
    with SessionLocal() as db:
        rows = list(db.scalars(select(OidcProvider).order_by(OidcProvider.id)))
        for row in rows:
            db.expunge(row)
        return rows


def _links(provider_id: int) -> list[tuple[str, str]]:
    with SessionLocal() as db:
        return sorted((link.subject, db.get(Account, link.account_id).name)  # type: ignore[union-attr]
                      for link in db.scalars(select(OidcLink).where(OidcLink.provider_id == provider_id)))


def _row(name: str) -> Account:
    with SessionLocal() as db:
        row = db.scalar(select(Account).where(Account.name == name))
        assert row is not None
        db.expunge(row)
        return row


# --- The address a provider gives -------------------------------------


def test_an_account_through_the_provider_only_follows_its_address_never_one_of_another_account(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    configure(client, provider)
    make_account("bea")
    with SessionLocal() as db:
        db.query(Account).filter_by(name="bea").one().email = "taken@example.com"
        db.commit()
    browser = fresh_browser()
    sign_in_via_oidc(browser, provider, sub="p-1", preferred_username="neo", email="neo@example.com")
    neo = _row("neo")
    assert (neo.sign_in, neo.email, neo.email_source) == ("oidc", "neo@example.com", "provider")
    # The provider says otherwise later: followed; an address another account has: never.
    sign_in_via_oidc(fresh_browser(), provider, sub="p-1", preferred_username="neo", email="neo2@example.com")
    assert _row("neo").email == "neo2@example.com"
    sign_in_via_oidc(fresh_browser(), provider, sub="p-1", preferred_username="neo", email="TAKEN@example.com")
    assert _row("neo").email == "neo2@example.com"


def test_an_account_with_a_password_is_offered_the_address_and_takes_it_with_its_password(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    configure(client, provider, auto_create=False)
    alex = make_account("alex", email="")
    member = TestClient(client.app, base_url="http://testserver", headers=client.headers, follow_redirects=False)
    sign_in(member, alex)
    back = link(member, provider, PASSWORD, sub="p-alex", email="alex@example.com")
    assert error_in(back) is None
    assert _row("alex").email == ""
    me = member.get("/api/auth/me").json()
    assert me["provider_email"] == "alex@example.com"
    # Taking it is a change of address (the shared module): it needs the own password.
    assert member.post("/api/oidc/me/address", json={"password": "wrong-password-1"}).status_code == 401
    assert member.post("/api/oidc/me/address", json={"password": PASSWORD}).json()["email"] == "alex@example.com"
    row = _row("alex")
    assert (row.email, row.provider_email) == ("alex@example.com", "")
    assert member.get("/api/auth/me").json()["provider_email"] == ""
    # The person took it: it is the account's own now and stays when the link goes.
    assert member.delete("/api/oidc/sso/link").status_code == 204
    assert _row("alex").email == "alex@example.com"


def test_dont_ask_again_keeps_the_offer_away_and_an_own_address_stays_when_the_link_goes(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    configure(client, provider, auto_create=False)
    alex = make_account("alex")
    with SessionLocal() as db:
        db.query(Account).filter_by(name="alex").one().email = "own@example.com"
        db.commit()
    member = TestClient(client.app, base_url="http://testserver", headers=client.headers, follow_redirects=False)
    sign_in(member, alex)
    link(member, provider, PASSWORD, sub="p-alex", email="alex@example.com")
    assert member.get("/api/auth/me").json()["provider_email"] == "alex@example.com"
    assert member.delete("/api/oidc/me/address").status_code == 204
    assert member.get("/api/auth/me").json()["provider_email"] == ""
    assert member.post("/api/oidc/me/address").status_code == 409
    assert member.delete("/api/oidc/sso/link").status_code == 204
    assert _row("alex").email == "own@example.com"


def test_an_address_from_a_provider_stays_while_another_link_holds(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    second = provider.network.add(FakeProvider("https://second.example.com"))  # type: ignore[attr-defined]
    configure(client, provider)
    add_provider(client, second, slug="second", label="Second")
    sign_in_via_oidc(fresh_browser(), provider, sub="p-1", preferred_username="neo", email="neo@example.com")
    with SessionLocal() as db:
        neo = db.query(Account).filter_by(name="neo").one()
        entry = db.query(OidcProvider).filter_by(slug="second").one()
        db.add(OidcLink(provider_id=entry.id, subject="s-1", account_id=neo.id, issuer=entry.issuer))
        db.commit()
        first = db.query(OidcProvider).filter_by(slug="sso").one().id
    assert client.delete(f"/api/oidc/admin/providers/{first}").status_code == 200
    assert _row("neo").email == "neo@example.com", "the second link still holds"
    with SessionLocal() as db:
        second_id = db.query(OidcProvider).filter_by(slug="second").one().id
    assert client.delete(f"/api/oidc/admin/providers/{second_id}").status_code == 200
    assert _row("neo").email == ""


# --- The operator ---------------------------------------------------------------------------------------------------


def test_the_account_list_marks_the_providers_and_the_operator_unlinks(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    entry = configure(client, provider, auto_create=False)
    alex = make_account("alex")
    member = TestClient(client.app, base_url="http://testserver", headers=client.headers, follow_redirects=False)
    sign_in(member, alex)
    link(member, provider, PASSWORD, sub="p-alex")
    listed = {row["name"]: row for row in client.get("/api/accounts").json()}
    assert listed["alex"]["providers"] == [{"id": entry["id"], "slug": "sso", "label": "Test SSO", "managed": ""}]
    assert listed["tester"]["providers"] == []
    refused = client.request("DELETE", f"/api/oidc/admin/accounts/{alex.id}/links/{entry['id']}",
                             json={"current_password": "not the password"})
    assert refused.status_code == 401
    done = client.request("DELETE", f"/api/oidc/admin/accounts/{alex.id}/links/{entry['id']}",
                          json={"current_password": PASSWORD})
    assert done.status_code == 204, done.text
    listed = {row["name"]: row for row in client.get("/api/accounts").json()}
    assert listed["alex"]["providers"] == []


def test_the_password_switch_needs_an_active_provider(client: TestClient, operator: Account,
                                                      provider: FakeProvider) -> None:
    refused = client.put("/api/settings", json={"password_login": False})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "provider_first"
    configure(client, provider, enabled=False)
    refused = client.put("/api/settings", json={"password_login": False})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "provider_first"
    entry = _entries()[0]
    body = {"label": entry.label, "issuer": entry.issuer, "client_id": entry.client_id, "enabled": True}
    assert client.put(f"/api/oidc/admin/providers/{entry.id}", json=body).status_code == 200
    assert client.put("/api/settings", json={"password_login": False}).status_code == 200
    # The operator always gets in with the password (the way back when the provider fails).
    methods = fresh_browser().get("/api/auth/methods").json()
    assert methods["password"] is False and methods["providers"] == [{"slug": "sso", "label": "Test SSO"}]


# --- Two instances on one host -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("suffix", ["_a", "_b"])
def test_two_instances_on_one_host_keep_their_attempts_apart(
    client: TestClient, operator: Account, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    configure(client, provider)
    monkeypatch.setattr(get_settings(), "cookie_suffix", suffix)
    oidc_store.configure()
    try:
        browser = fresh_browser()
        target = location(browser.get("/api/oidc/sso/start", params={"next": "/n/1"}))
        assert browser.cookies.get(f"nexnotes_oidc{suffix}") and browser.cookies.get(f"nexnotes_oidc_next{suffix}")
        assert browser.cookies.get("nexnotes_oidc") is None
        # The other instance's attempt (no suffix) is not this one's.
        other = fresh_browser()
        other.cookies.set("nexnotes_oidc", browser.cookies.get(f"nexnotes_oidc{suffix}") or "", path="/api/oidc")
        params = provider.authorize(target)
        assert error_in(other.get("/api/oidc/sso/callback", params=params)) == "oidc_state_mismatch"
        assert location(browser.get("/api/oidc/sso/callback", params=params)) == "/n/1"
    finally:
        monkeypatch.setattr(get_settings(), "cookie_suffix", "")
        oidc_store.configure()


# --- The log ------------------------------------------------------------------------------------------------------


def test_no_secret_leaves_a_trace_in_the_log(client: TestClient, operator: Account, provider: FakeProvider,
                                             caplog: pytest.LogCaptureFixture) -> None:
    configure(client, provider)
    caplog.set_level(logging.DEBUG)
    browser = fresh_browser()
    target = location(browser.get("/api/oidc/sso/start"))
    params = provider.authorize(target)
    back = browser.get("/api/oidc/sso/callback", params=params)
    assert location(back) == "/"
    sent = oidc_helpers.fakes.query_of(target)
    log = caplog.text
    for secret in (provider.client_secret, params["code"], params["state"], sent["code_challenge"], sent["nonce"]):
        assert secret not in log
    assert "alex@example.com" not in log


def test_a_blocked_account_does_not_come_in_through_the_provider(client: TestClient, operator: Account,
                                                                 provider: FakeProvider) -> None:
    configure(client, provider)
    sign_in_via_oidc(fresh_browser(), provider, sub="p-1", preferred_username="neo")
    neo = _row("neo")
    assert client.post(f"/api/accounts/{neo.id}/block", json={"current_password": PASSWORD}).status_code == 204
    browser = fresh_browser()
    back = sign_in_via_oidc(browser, provider, sub="p-1", preferred_username="neo")
    assert error_in(back) == "account_blocked" and browser.get("/api/auth/me").status_code == 401


def test_a_start_without_a_page_forgets_the_page_of_an_earlier_start(client: TestClient, operator: Account,
                                                                     provider: FakeProvider) -> None:
    configure(client, provider)
    browser = fresh_browser()
    location(browser.get("/api/oidc/sso/start", params={"next": "/b/old"}))
    assert (browser.cookies.get("nexnotes_oidc_next") or "").strip('"') == "/b/old"
    target = location(browser.get("/api/oidc/sso/start"))
    assert browser.cookies.get("nexnotes_oidc_next") is None
    assert location(oidc_helpers.come_back(browser, provider, target)) == "/"


# --- An invitation at a known link ----------------------------------------------------------------------------------


def _invite(role: str) -> str:
    with SessionLocal() as db:
        boss = db.scalar(select(Account).where(Account.role == OPERATOR))
        assert boss is not None
        _invite_row, token = accounts.create_invite(db, boss, days=7, role=role)
        return token


@pytest.mark.parametrize(("before", "invited", "after"), [
    (MEMBER, MEMBER, MEMBER), (MEMBER, OPERATOR, OPERATOR), (OPERATOR, MEMBER, OPERATOR)])
def test_an_invitation_at_a_known_link_adds_its_role_to_the_account_and_never_takes_one_away(
    client: TestClient, operator: Account, provider: FakeProvider, before: str, invited: str, after: str
) -> None:
    configure(client, provider)
    sign_in_via_oidc(fresh_browser(), provider, sub="p-1", preferred_username="dora")
    with SessionLocal() as db:
        db.query(Account).filter_by(name="dora").one().role = before
        db.commit()
    token = _invite(invited)
    browser = fresh_browser()
    assert location(sign_in_via_oidc(browser, provider, sub="p-1", preferred_username="dora", invite=token)) == "/"
    assert browser.get("/api/auth/me").json()["name"] == "dora"
    assert _row("dora").role == after
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Invite)) == 0, "the invitation is used up"


def test_an_invitation_used_meanwhile_still_lets_a_known_link_in_without_the_role(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    configure(client, provider)
    sign_in_via_oidc(fresh_browser(), provider, sub="p-1", preferred_username="dora")
    token = _invite(OPERATOR)
    browser = fresh_browser()
    where = start(browser, invite=token)
    with SessionLocal() as db:
        db.execute(delete(Invite))
        db.commit()
    assert location(come_back(browser, provider, where)) == "/"
    assert browser.get("/api/auth/me").json()["name"] == "dora" and _row("dora").role == MEMBER


# --- "Second factor required": not forced by a sign-in through a provider that checks it -------


def _required_with_linked_password_account(
    client: TestClient, provider: FakeProvider, *, trusts: bool
) -> tuple[Account, dict]:
    made = oidc_helpers.configure(client, provider, auto_create=False, trusts_second_factor=trusts)
    anna = make_account("anna")
    with SessionLocal() as db:
        db.add(OidcLink(provider_id=made["id"], subject="anna-1", account_id=anna.id, issuer=provider.issuer))
        settings_service.save(db, {"two_factor_required": True})
    return anna, made


def _setup_asked(browser: TestClient) -> bool:
    me = browser.get("/api/auth/me")
    assert me.status_code == 200, me.text
    return bool(me.json()["second_factor_setup_required"])


def test_required_second_factor_does_not_force_a_sign_in_through_a_provider_that_checks_it_but_does_the_password(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    anna, _ = _required_with_linked_password_account(client, provider, trusts=True)
    through_provider = fresh_browser()
    assert location(sign_in_via_oidc(through_provider, provider, sub="anna-1", preferred_username="anna")) == "/"
    assert _setup_asked(through_provider) is False
    assert through_provider.get("/api/oidc/me").status_code == 200
    # The same account with its password: asked, as before.
    with_password = TestClient(client.app, base_url="http://testserver", headers=client.headers, follow_redirects=False)
    sign_in(with_password, anna)
    assert _setup_asked(with_password) is True
    blocked = with_password.get("/api/oidc/me")
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "second_factor_setup_required"
    # Both sessions side by side: one does not decide for the other.
    assert through_provider.get("/api/oidc/me").status_code == 200


def test_required_second_factor_still_forces_a_provider_that_does_not_check_it(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    _required_with_linked_password_account(client, provider, trusts=False)
    browser = fresh_browser()
    assert location(sign_in_via_oidc(browser, provider, sub="anna-1", preferred_username="anna")) == "/"
    assert _setup_asked(browser) is True
    assert browser.get("/api/oidc/me").status_code == 403


# --- konten 1.4.0: the passkey after a provider, and accounts through trusted providers only ---------------------------

#: A public https address: there an account without a password can add a passkey (``passkeys.can_add``).
PUBLIC = "https://notes.example.com"


def _https() -> TestClient:
    """A browser without a session on the public address (its cookies are ``Secure`` there), not following
    redirects."""
    return TestClient(app, base_url=PUBLIC, follow_redirects=False, headers=fresh_browser().headers)


def _server(**values: object) -> None:
    with SessionLocal() as db:
        settings_service.save(db, values)


def _account_at(entries: list[int], name: str, *, password: bool = False) -> int:
    """An account (without a password unless ``password``) linked as ``<name>-<n>`` to each provider entry."""
    with SessionLocal() as db:
        row = Account(name=name, role=MEMBER, sign_in=SIGN_IN_PASSWORD if password else SIGN_IN_OIDC,
                      password_hash=hash_password(PASSWORD) if password else "", email=f"{name}@example.com")
        db.add(row)
        db.flush()
        for number, entry in enumerate(entries):
            db.add(OidcLink(provider_id=entry, subject=f"{name}-{number}", account_id=row.id, issuer=ISSUER))
        db.commit()
        return row.id


def _passkey_for(account_id: int, *, password: str = "") -> Device:
    """A passkey added on the account page in a session of just now, on the public address (the first one brings
    recovery codes)."""
    with SessionLocal() as db:
        row = db.get(Account, account_id)
        assert row is not None
        token = start_session(db, row, "127.0.0.1", "tests")
    browser = _https()
    browser.cookies.set(SESSION_COOKIE, token)
    device = Device(PUBLIC, "notes.example.com")
    begun = browser.post("/api/auth/passkeys/begin", json={"password": password}, headers={"origin": PUBLIC})
    assert begun.status_code == 200, begun.text
    done = browser.post("/api/auth/passkeys/finish", headers={"origin": PUBLIC}, json={
        "token": begun.json()["token"], "name": "Phone", "credential": device.create(begun.json()["options"])})
    assert done.status_code == 200, done.text
    return device


def _passkey_sign_in(browser: TestClient, device: Device) -> Any:
    begun = browser.post("/api/auth/passkey/begin", headers={"origin": PUBLIC})
    assert begun.status_code == 200, begun.text
    return browser.post("/api/auth/passkey/finish", headers={"origin": PUBLIC}, json={
        "token": begun.json()["token"], "credential": device.get(begun.json()["options"])})


def _me(browser: TestClient) -> dict[str, Any]:
    me = browser.get("/api/auth/me")
    assert me.status_code == 200, me.text
    return me.json()


def test_after_an_untrusted_provider_an_account_without_a_password_gives_its_passkey(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    """konten 1.4.0: after a provider that is not trusted with the second factor ``common.next_step`` decides as after
    the password. An account without a password whose factor is a passkey waits for it on the sign-in page's code
    step (``passkey=1``, the code field for its recovery codes), and the passkey finishes the sign-in."""
    entry = add_provider(client, provider, trusts_second_factor=False)
    _server(public_url=PUBLIC)
    device = _passkey_for(_account_at([entry["id"]], "nora"))
    _server(two_factor_required=True)
    browser = _https()
    back = sign_in_via_oidc(browser, provider, sub="nora-0")
    assert location(back) == "/login?step=code&passkey=1"
    assert browser.cookies.get(PENDING_COOKIE)
    assert browser.get("/api/auth/me").status_code == 401
    done = _passkey_sign_in(browser, device)
    assert done.status_code == 200, done.text
    me = _me(browser)
    assert me["name"] == "nora" and me["second_factor_setup_required"] is False
    assert not browser.cookies.get(PENDING_COOKIE)


def test_after_an_untrusted_provider_no_code_field_once_no_recovery_code_is_left(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    """As after the password (``code: false``): a passkey alone and no recovery code left, ``code=0``."""
    entry = add_provider(client, provider, trusts_second_factor=False)
    _server(public_url=PUBLIC)
    nora = _account_at([entry["id"]], "nora")
    _passkey_for(nora)
    _server(two_factor_required=True)
    with SessionLocal() as db:
        row = db.get(Account, nora)
        assert row is not None
        row.totp_recovery = ""
        db.commit()
    back = sign_in_via_oidc(_https(), provider, sub="nora-0")
    assert location(back) == "/login?step=code&passkey=1&code=0"


def test_after_a_trusted_provider_the_passkey_is_not_asked(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    """The same account through a provider the entry trusts with the second factor goes straight in (also where it is
    linked to an untrusted provider as well, so that its devices and keys are not spared)."""
    entry = add_provider(client, provider, trusts_second_factor=True)
    other = add_provider(client, provider, slug="other", label="Other", trusts_second_factor=False)
    _server(public_url=PUBLIC)
    _passkey_for(_account_at([entry["id"], other["id"]], "nora"))
    _server(two_factor_required=True)
    browser = _https()
    assert location(sign_in_via_oidc(browser, provider, sub="nora-0")) == "/"
    assert not browser.cookies.get(PENDING_COOKIE)
    me = _me(browser)
    assert me["name"] == "nora" and me["second_factor_setup_required"] is False
    assert browser.get("/api/oidc/me").status_code == 200


def test_after_an_untrusted_provider_a_password_account_with_a_passkey_alone_waits_for_it(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    """A password account whose only second factor is a passkey waits for it after an untrusted provider too, and
    "Sign-in with a password is turned off" does not hold back a sign-in parked after a provider."""
    entry = add_provider(client, provider, trusts_second_factor=False)
    _server(public_url=PUBLIC)
    device = _passkey_for(_account_at([entry["id"]], "paula", password=True), password=PASSWORD)
    _server(two_factor_required=True, password_login=False)
    browser = _https()
    assert location(sign_in_via_oidc(browser, provider, sub="paula-0")) == "/login?step=code&passkey=1"
    assert browser.get("/api/auth/me").status_code == 401
    done = _passkey_sign_in(browser, device)
    assert done.status_code == 200, done.text
    assert _me(browser)["name"] == "paula"


def _devices_and_keys_wait(account_id: int) -> bool:
    from app.services.geraete_store import GeraeteStore
    from app.services.schluessel_store import KeyStore

    with SessionLocal() as db:
        holder = GeraeteStore(db).holder(account_id)
        assert holder is not None
        keys = KeyStore(db).keys_wait(account_id)
        assert holder.factor_owed is keys
        return keys


def _session_me(account_id: int) -> dict[str, Any]:
    """``me`` in a session that did not come through a provider checking the factor (as a key or a device has)."""
    with SessionLocal() as db:
        row = db.get(Account, account_id)
        assert row is not None
        token = start_session(db, row, "127.0.0.1", "tests")
    browser = _https()
    browser.cookies.set(SESSION_COOKIE, token)
    return _me(browser)


def test_an_account_through_trusted_providers_only_keeps_its_devices_and_keys(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    """konten 1.4.0 (``trusted_providers_only``): an account without a password linked only to providers the entry
    trusts with the second factor keeps its paired devices and keys where a factor is required of everybody and a
    passkey could be added; ``me`` says ``none``. A link to one more provider that is not trusted: they rest, as
    before, until the account has a passkey. A password account linked to a trusted provider only: unchanged."""
    trusted = add_provider(client, provider, trusts_second_factor=True)
    untrusted = add_provider(client, provider, slug="other", label="Other", trusts_second_factor=False)
    _server(public_url=PUBLIC, two_factor_required=True)
    only = _account_at([trusted["id"]], "tara")
    me = _session_me(only)
    assert me["factor_state"] == "none" and me["second_factor_setup_required"] is False
    assert _devices_and_keys_wait(only) is False
    both = _account_at([trusted["id"], untrusted["id"]], "tom")
    assert _devices_and_keys_wait(both) is True
    me = _session_me(both)
    assert me["factor_state"] == "required" and me["second_factor_setup_required"] is True
    with_password = _account_at([trusted["id"]], "petra", password=True)
    assert _devices_and_keys_wait(with_password) is True


# --- Linking without a password (oidc 1.4.0) ---------------------------------------------------------------------------


def _lea_and_another_provider(
    client: TestClient, provider: FakeProvider, browser: TestClient, **form: Any
) -> FakeProvider:
    """``lea`` came through ``sso`` and has no password; ``new`` is a second active provider."""
    configure(client, provider, auto_create=True, **form)
    other = provider.network.add(FakeProvider("https://new.example.com"))  # type: ignore[attr-defined]
    other.person = {"sub": "lea-new", "preferred_username": "lea"}
    add_provider(client, other, slug="new", label="New")
    assert location(sign_in_via_oidc(browser, provider, sub="lea-old", preferred_username="lea")) == "/"
    assert _me(browser)["name"] == "lea"
    return other


def _subjects(name: str) -> set[str]:
    with SessionLocal() as db:
        return set(db.scalars(select(OidcLink.subject).join(Account, Account.id == OidcLink.account_id)
                              .where(Account.name == name)))


def test_the_account_says_how_it_confirms_a_linking_never_the_request(
    client: TestClient, operator: Account, provider: FakeProvider
) -> None:
    lea = fresh_browser()
    other = _lea_and_another_provider(client, provider, lea)
    tom = fresh_browser()
    sign_in(tom, make_account("tom"))
    assert error_in(link(tom, provider, PASSWORD, sub="tom-old")) is None
    assert [(row["confirm"], row["confirm_label"], row["only"]) for row in tom.get("/api/oidc/me").json()] == [
        ("password", "", False), ("password", "", False)]
    assert [(row["confirm"], row["confirm_label"], row["only"]) for row in lea.get("/api/oidc/me").json()] == [
        ("provider", "Test SSO", True), ("provider", "Test SSO", False)]
    # tom has a password: none sent is a wrong one, although his provider could confirm him.
    refused = tom.post("/api/oidc/new/link", json={"password": ""})
    assert refused.status_code == 401 and refused.json()["detail"]["code"] == "wrong_password", refused.text
    assert "set-cookie" not in refused.headers
    straight = tom.post("/api/oidc/new/link", json={"password": PASSWORD}).json()["url"]
    assert straight.startswith(f"{other.base}/authorize?")
    # lea has none: one sent along changes nothing, her provider confirms her.
    for sent in ("", PASSWORD):
        url = lea.post("/api/oidc/new/link", json={"password": sent}).json()["url"]
        assert url.startswith(f"{provider.base}/authorize?") and "max_age=300" in url


@pytest.mark.parametrize(("step", "owes"), [("confirm", False), ("confirm", True), ("link", False), ("link", True)])
def test_a_session_that_still_owes_its_second_factor_finishes_neither_step_of_a_linking(
    client: TestClient, operator: Account, provider: FakeProvider, step: str, owes: bool
) -> None:
    _server(public_url=PUBLIC)
    lea = _https()
    other = _lea_and_another_provider(client, provider, lea, trusts_second_factor=False)
    url, fake = lea.post("/api/oidc/new/link", json={"password": ""}).json()["url"], provider
    if step == "link":
        url, fake = location(come_back(lea, provider, url)), other
        assert url.startswith(f"{other.base}/authorize?")
    # The operator asks a second factor of everybody while the browser is away at the provider.
    _server(two_factor_required=owes)
    assert _me(lea)["second_factor_setup_required"] is owes
    onward = location(come_back(lea, fake, url))
    if owes:
        assert onward == "/settings?error=oidc_link_mismatch"
    elif step == "confirm":
        assert onward.startswith(f"{other.base}/authorize?")
    else:
        assert onward == "/settings?linked=new"
    assert _subjects("lea") == ({"lea-old", "lea-new"} if step == "link" and not owes else {"lea-old"})


# --- Taking the address of a provider, up to where it counts -----------------------------------------------------------


def _send_waiting_mails() -> None:
    """The round of the outbox the background work runs (switched off in the tests)."""
    with SessionLocal() as db:
        nexpost.outbox.run_once(PostStore(db))


@pytest.mark.parametrize("mail_server", [True, False])
def test_the_address_of_a_provider_counts_after_its_link_where_mails_go_out_and_at_once_without(
    client: TestClient, operator: Account, provider: FakeProvider, sent: list[EmailMessage], mail_server: bool
) -> None:
    configure(client, provider, auto_create=False)
    if not mail_server:
        _server(smtp_host="")
    alex = _https()  # ``sent`` gives nexnotes a public https address
    sign_in(alex, make_account("alex", email=""))
    assert error_in(link(alex, provider, PASSWORD, sub="p-alex", email="alex@example.com")) is None
    sent.clear()
    for wrong in ({}, {"password": "not the password"}):
        refused = alex.post("/api/oidc/me/address", json=wrong)
        assert refused.status_code == 401 and refused.json()["detail"]["code"] == "wrong_password", refused.text
    assert (_me(alex)["email"], _me(alex)["provider_email"], sent) == ("", "alex@example.com", [])
    taken = alex.post("/api/oidc/me/address", json={"password": PASSWORD})
    assert taken.status_code == 200, taken.text
    me = _me(alex)
    # The offer is gone either way: an address that waits for its link is not offered again.
    assert (me["email"], me["pending_email"] or "", me["provider_email"]) == (
        ("", "alex@example.com", "") if mail_server else ("alex@example.com", "", ""))
    _send_waiting_mails()
    assert [mail["To"] for mail in sent] == (["alex@example.com"] if mail_server else [])
    if mail_server:
        body = sent[0].get_body(("plain",)).get_content()  # type: ignore[union-attr]
        token = re.search(r"/email/([\w-]+)", body)
        assert token is not None, body
        assert fresh_browser().post(f"/api/email/{token[1]}").status_code == 200
        me = _me(alex)
        assert (me["email"], me["pending_email"] or "") == ("alex@example.com", "")
