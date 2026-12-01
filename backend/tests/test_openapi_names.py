"""E53: every route and schema nexnotes' API description named before the settings pass keeps its name. Each
operationId, summary and schema name of the branch konten (``tests/data/openapi_names_konten.json``) is still there
as it was; new routes and schemas may come. The description is nexnotes' own (``app.openapi()``, what
``/api/openapi.json`` serves with ``NEXNOTES_API_DOCS``)."""

from __future__ import annotations

import json
from pathlib import Path

from app.main import app

KONTEN = json.loads((Path(__file__).parent / "data" / "openapi_names_konten.json").read_text(encoding="utf-8"))


#: The routes the module geraete took over (iPhone, iPad and Mac): their operationIds stay (``routers/app_pairing.py``),
#: the summaries are the module's.
GERAETE_ROUTES = {
    "POST /api/app-connect", "GET /api/app-devices", "POST /api/app-pairing", "GET /api/app-pairing/{pairing_id}",
    "GET /api/app/1/devices", "POST /api/app/1/devices", "DELETE /api/app/1/devices/{device_id}",
    "POST /api/app/1/pairing/code", "POST /api/app/1/pairing/{pairing_id}/key", "DELETE /api/app/1/push",
    "PUT /api/app/1/push",
}
#: Bodies of those routes that went with nexnotes' own code or into the module (``PushIn``, since geraete 0.1.1
#: ``NexgeraetePushIn``, G59), and names FastAPI no longer needs to lengthen once the clashing body went (``CodeIn`` of
#: totp; ``ConnectIn`` of nextasks, which clashed with ``ConnectIn`` of the old ``app_pairing``). Since geraete 0.1.1
#: ``AddressIn`` of oidc and ``NameIn`` of accounts are back under their names of before.
GERAETE_SCHEMAS = {"DeviceIn", "KeyIn", "PairingIn", "PushIn", "app__routers__app1__CodeIn",
                   "app__routers__app_pairing__ConnectIn", "app__routers__nextasks__ConnectIn",
                   "app__routers__totp__CodeIn"}


def _names() -> dict[str, dict[str, str | None]]:
    described = app.openapi()
    return {
        f"{method.upper()} {path}": {"operationId": operation.get("operationId"), "summary": operation.get("summary")}
        for path, operations in described["paths"].items()
        for method, operation in operations.items()
    }


def test_every_route_of_before_keeps_its_operation_id_and_summary() -> None:
    now = _names()
    changed = {route: (before, now.get(route)) for route, before in KONTEN["routes"].items() if now.get(route) != before}
    taken_over = {route: pair for route, pair in changed.items() if route in GERAETE_ROUTES}
    assert {route: pair for route, pair in changed.items() if route not in taken_over} == {}
    assert all(pair[1] is not None and pair[0]["operationId"] == pair[1]["operationId"] for pair in taken_over.values())
    assert len(KONTEN["routes"]) > 300


#: Since teilen 0.1.0 (nexnotes 1.3.0) the module's ``LevelIn`` sits beside nexnotes' own two (``routers/shares.py``,
#: ``routers/app1_share.py``), and FastAPI names all three by their module (``app__routers__shares__LevelIn`` …). Only
#: the name in the description changes; the body of every route stays ``{"level"}``.
TEILEN_SCHEMAS = {"LevelIn"}


def test_every_schema_of_before_keeps_its_name() -> None:
    schemas = set(app.openapi().get("components", {}).get("schemas", {}))
    assert sorted(set(KONTEN["schemas"]) - schemas - GERAETE_SCHEMAS - TEILEN_SCHEMAS) == []


def test_the_names_this_pass_had_changed_are_back() -> None:
    now = _names()
    assert now["POST /api/auth/access/disconnect"]["summary"] == (
        "Disconnect all: every device, API token and passkey of the account")
    assert now["GET /api/locales"] == {"operationId": "list_locales_api_locales_get",
                                       "summary": "Languages the operator added"}
