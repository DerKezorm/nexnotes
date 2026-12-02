"""The routes of the shared module immich (NOTES-31): ``/api/immich`` for the page (with connecting and the operator's
card) and ``/api/app/1/immich`` for the iPhone app (reading, the dialog and taking only; ``hello.features`` names
``immich``). Who asks comes from ``deps.require_account``, which takes a browser's session and a paired device's token
alike; refusals in nexnotes' form (``errors.error``)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..deps import Account
from ..errors import error
from ..services.immich_store import request_store, viewer_of
from ..vendor.neximmich import api as immich_api

#: The module's bodies under names of their own in the description, beside nexnotes' own schemas (E53).
SCHEMA_NAMES = {"KeyIn": "ImmichKeyIn", "SearchIn": "ImmichSearchIn", "TakeIn": "ImmichTakeIn",
                "AdminIn": "ImmichAdminIn"}


def _viewer(account: Account) -> Any:
    return viewer_of(account)


def _refusal(code: str, message: str, status: int, values: dict[str, Any]) -> Exception:
    return error(code, message, status, **values)


def module_router(prefix: str, *, setup: bool) -> APIRouter:
    return immich_api.router(viewer=_viewer, store=request_store, prefix=prefix, setup=setup, error=_refusal,
                             tags=["immich"], schema_names=SCHEMA_NAMES)
