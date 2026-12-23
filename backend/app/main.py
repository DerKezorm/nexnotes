"""Entry point: the FastAPI app, routers, background tasks, the built frontend."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, private
from .config import get_settings
from .db import SessionLocal, init_db
from .deps import require_operator, whats_new_viewer
from .errors import detail
from .middleware import (
    ForwardedProtoMiddleware,
    GuardMiddleware,
    RequestContextMiddleware,
    SymbolNamesMiddleware,
    unhandled_error,
)
from .routers import (
    about,
    api_v1,
    api_v1_cards,
    api_v1_write,
    auth,
    connections,
    export,
    folders,
    health,
    history,
    invites,
    oidc,
    server_mail,
    server_signin,
    trash,
)
from .routers import accounts as accounts_router
from .routers import app1 as app1_router
from .routers import app1_files as app1_files_router
from .routers import app1_import as app1_import_router
from .routers import app1_member as app1_member_router
from .routers import app1_share as app1_share_router
from .routers import app1_smart as app1_smart_router
from .routers import app1_trash as app1_trash_router
from .routers import app_links as app_links_router
from .routers import app_pairing as app_pairing_router
from .routers import attachments as attachments_router
from .routers import avatars as avatars_router
from .routers import backups as backups_router
from .routers import canvas_boards as canvas_boards_router
from .routers import contacts as contacts_router
from .routers import guide as guide_router
from .routers import immich as immich_router
from .routers import logs as logs_router
from .routers import mcp as mcp_router
from .routers import nexdesign_designs as nexdesign_designs_router
from .routers import nexlore as nexlore_router
from .routers import nextasks as nextasks_router
from .routers import notelinks as notelinks_router
from .routers import notes as notes_router
from .routers import notes_list as notes_list_router
from .routers import notify as notify_router
from .routers import ocr as ocr_router
from .routers import passkeys as passkeys_router
from .routers import search as search_router
from .routers import settings as settings_router
from .routers import shares as shares_router
from .routers import smart_folders as smart_folders_router
from .routers import tags as tags_router
from .routers import tokens as tokens_router
from .routers import totp as totp_router
from .routers import vault as vault_router
from .routers import verbinden as verbinden_router
from .security import HashingBusy, purge_sessions
from .services import (
    backups,
    cleanup,
    geraete_store,
    immich_store,
    locales,
    logs,
    oidc_store,
    post_store,
    settings_service,
    teilen_store,
    totp,
    updates,
    widget_push,
)
from .services.konten_store import KontenStore
from .vendor import nexoidc, nexwasneu
from .vendor.nexkonten import factor as konten_factor
from .vendor.nexkonten import setup as konten_setup
from .vendor.nexsprachen import api as nexsprachen_api
from .vendor.nexwasneu import api as wasneu_api

logger = logging.getLogger("nexnotes")

#: The operationIds of /api/locales in /api/openapi.json from before the module sprachen (E51); they stay.
LOCALES_OPERATION_IDS = {
    "list": "list_locales_api_locales_get",
    "read": "read_locale_api_locales__code__get",
    "upload": "upload_locale_api_locales__code__put",
    "remove": "delete_locale_api_locales__code__delete",
}

#: The daily run of the module geraete in the cleanup's rounds.
DEVICE_SWEEP = "idle devices"

#: The frame's routers. The note features add theirs here (``FEATURE_ROUTERS``), each a module with ``router``.
ROUTERS = [
    health, about, logs_router, auth, totp_router, passkeys_router, oidc, accounts_router, invites,
    settings_router, server_signin, server_mail, connections,
    backups_router, avatars_router,
]
#: Routers of the note features (notes, folders, search, sharing ...), registered after the frame's.
#: The vault comes early: its start puts the locked notes into the hooks the others read at their own start.
FEATURE_ROUTERS: list = [folders, notes_router, vault_router, tags_router, search_router, history, trash,
                         notes_list_router, export, attachments_router, ocr_router, shares_router, notify_router,
                         mcp_router, smart_folders_router, nextasks_router, tokens_router, guide_router,
                         app_pairing_router, app1_router, app1_member_router, app1_smart_router, app1_trash_router,
                         app1_files_router, app1_share_router, app1_import_router, app_links_router,
                         verbinden_router, nexlore_router, contacts_router, canvas_boards_router, notelinks_router,
                         nexdesign_designs_router]


def _read_log_mode() -> tuple[str, datetime | None]:
    with SessionLocal() as db:
        mode = settings_service.get(db, "log_mode")
        raw = settings_service.get(db, "log_mode_until")
    until = datetime.fromisoformat(raw).astimezone(UTC) if raw else None
    return str(mode or logs.DEFAULT_MODE), until


def _write_log_mode(mode: str, until: datetime | None) -> None:
    with SessionLocal() as db:
        settings_service.save(db, {"log_mode": mode, "log_mode_until": until.isoformat() if until else None})


def _retry_connections() -> None:
    from .services.verbinden_store import CONFIG, VerbindenStore
    from .vendor import nexverbinden

    with SessionLocal() as db:
        nexverbinden.retry_waiting(VerbindenStore(db), CONFIG, datetime.now(UTC))


async def _sweep_forever(stop: asyncio.Event) -> None:
    """Enrolments and sign-ins waiting for their second factor run out; what ran out goes from memory, ended
    sessions from the database once an hour (they stayed until someone showed them again)."""
    rounds = 0
    while not stop.is_set():
        totp.sweep()
        # System mail waiting in the outbox goes out (the shared post module), in a thread: SMTP blocks.
        try:
            await asyncio.to_thread(post_store.run_due)
        except Exception:
            logger.exception("Outbox round failed")
        if rounds % 5 == 0:
            # Revocations of connections with other nex apps that did not reach the partner (module verbinden).
            try:
                await asyncio.to_thread(_retry_connections)
            except Exception:
                logger.exception("Retrying revocations of connections failed")
        if rounds % 60 == 0:
            with SessionLocal() as db:
                purge_sessions(db)
            # The update look (module updates): only while an operator's device wants new versions (U24, G56), at
            # most one question a day, each version told once; else nothing (U19).
            try:
                await asyncio.to_thread(updates.look_once)
            except Exception:
                logger.exception("The update look failed")
        rounds += 1
        try:
            await asyncio.wait_for(stop.wait(), 60)
        except TimeoutError:
            continue


def _backup_before_update() -> None:
    """A new version starting on data of an older one: a backup first, the way back if the new version goes wrong.
    Nothing to keep on a fresh data folder."""
    from sqlalchemy import inspect

    from .db import engine

    if not inspect(engine).has_table("settings"):
        return
    with SessionLocal() as db:
        known = str(settings_service.get(db, "running_version") or "")
    if known and known != __version__:
        logger.info("nexnotes %s starts on data of %s; a backup comes first", __version__, known)
        backups.create(kind=backups.UPDATE, note=f"before {__version__}")


def _remember_version() -> None:
    with SessionLocal() as db:
        if settings_service.get(db, "running_version") != __version__:
            settings_service.save(db, {"running_version": __version__})


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    logs.setup()
    settings = get_settings()
    # The shared backup module on this data folder (a test may have moved it since the import).
    backups.configure()
    # What a stopped backup left behind (a hidden part, an empty archive) goes at once (sicherung 1.0.1).
    backups.tidy_at_start()
    # Said at every start while it lasts: a database on a share can lose notes.
    backups.warn_at_start()
    backups.apply_pending()
    _backup_before_update()
    init_db()
    # A restore that failed at this start: the operators hear it once (the log; the page says it too).
    backups.report_failed_restore()
    _remember_version()
    # The update check on this data (module updates); no bell, a look in the background only for devices (U24).
    updates.configure()
    # Devices unused for a year are disconnected (module geraete, G27), once a day.
    if all(name != DEVICE_SWEEP for name, _job in cleanup._jobs):
        cleanup.register(DEVICE_SWEEP, geraete_store.sweep, every=24 * 3600)
    # The TLS context of the calls to providers and authentik, read once here outside the event loop (vendor/nexoidc).
    await nexoidc.warm()
    private.tighten_all()
    logs.attach_store(_read_log_mode, _write_log_mode)
    logs.apply_stored_mode()
    for directory in (settings.locales_dir, backups.media_root()):
        if directory is not None:
            directory.mkdir(parents=True, exist_ok=True)
    # What a stopped upload of a language file left in its folder (module sprachen, E52); configured on import.
    locales.tidy_at_start()
    added = locales.available()
    if added:
        logger.info("Languages added by the operator: %s", ", ".join(locale.code for locale in added))
    stop = asyncio.Event()
    tasks: list[asyncio.Task[None]] = []
    settings.resolved_secret_key()
    if not settings.disable_background:
        tasks.append(asyncio.create_task(logs.run_forever(stop)))
        tasks.append(asyncio.create_task(backups.run_forever(stop)))
        tasks.append(asyncio.create_task(cleanup.run_forever(stop)))
        tasks.append(asyncio.create_task(_sweep_forever(stop)))
        tasks.append(asyncio.create_task(widget_push.WIDGETS.run_forever(stop)))
    logger.info("nexnotes %s started sqlite=%s", __version__, sqlite3.sqlite_version)
    with SessionLocal() as db:
        konten_setup.announce_setup(KontenStore(db))
    # NEXNOTES_SECOND_FACTOR_OFF: a warning in the log while the emergency hammer holds.
    konten_factor.announce_switched_off()
    try:
        yield
    finally:
        stop.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("nexnotes stopped")


app = FastAPI(
    title="nexnotes",
    version=__version__,
    lifespan=lifespan,
    docs_url="/api/docs" if get_settings().api_docs else None,
    openapi_url="/api/openapi.json" if get_settings().api_docs else None,
    redoc_url=None,
)
# Added last, runs first: the request id and headers wrap everything, the guard sits inside it.
# Innermost: the symbols' short names of the published iPhone app (1.5.0) are translated next to the routes.
app.add_middleware(SymbolNamesMiddleware)
app.add_middleware(GuardMiddleware)
app.add_middleware(RequestContextMiddleware)
# Outermost: the scheme a trusted proxy reports is known before anything looks at the request.
app.add_middleware(ForwardedProtoMiddleware)


@app.exception_handler(RequestValidationError)
async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    fields = [".".join(str(part) for part in error.get("loc", ()) if part != "body") for error in exc.errors()]
    return JSONResponse(
        status_code=422, content={"detail": detail("invalid_input", "The input is not valid.", fields=fields)}
    )


@app.exception_handler(OverflowError)
async def _too_large_a_number(_request: Request, _exc: OverflowError) -> JSONResponse:
    # A number past what SQLite holds (an id like 99999999999999999999 in the address): not a fault of the server.
    return JSONResponse(status_code=422, content={"detail": detail("invalid_input", "The input is not valid.")})


@app.exception_handler(HashingBusy)
async def _hashing_busy(_request: Request, _exc: HashingBusy) -> JSONResponse:
    # Every slot for checking a password stayed taken for 15 s: many sign-ins at once, as in a flood of guesses.
    return JSONResponse(status_code=503, headers={"Retry-After": "5"},
                        content={"detail": detail("busy", "The server is busy. Try again in a moment.")})


@app.exception_handler(UnicodeEncodeError)
async def _not_unicode(_request: Request, _exc: UnicodeEncodeError) -> JSONResponse:
    # JSON may carry a lone surrogate ("\ud800"); no file name, path or database text can hold it.
    return JSONResponse(status_code=422, content={"detail": detail("invalid_input", "The input is not valid.")})


@app.exception_handler(StarletteHTTPException)
async def _plain_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # FastAPI's own 400 for a body that is not JSON carries only a text; give it a code like every other answer.
    if exc.status_code == 400 and isinstance(exc.detail, str):
        return JSONResponse(status_code=400, content={"detail": detail("invalid_input", "The input is not valid.")})
    # A file under /assets/ that is not there (an old page after an update), or a path no route knows: the same
    # answer as every other "not found", not Starlette's bare text.
    if exc.status_code == 404 and isinstance(exc.detail, str):
        return JSONResponse(status_code=404, content={"detail": detail("not_found", "Not found.")})
    return await http_exception_handler(request, exc)


app.add_exception_handler(Exception, unhandled_error)
# The API for programs answers its own way (NOTES-25): codes with their status, ``fields`` for a query it cannot read.
app.add_exception_handler(api_v1.Refused, api_v1.refused)
app.add_exception_handler(api_v1.apiv1.BadInput, api_v1.bad_input)

for module in ROUTERS + FEATURE_ROUTERS:
    app.include_router(module.router)
# The operator's own languages (module sprachen 1.0.0): /api/locales as before, read without signing in.
app.include_router(nexsprachen_api.router(
    operator=require_operator,
    # The names these routes had in /api/openapi.json before the module (FastAPI's, from nexnotes' own router).
    operation_ids=LOCALES_OPERATION_IDS,
    schema_names={"LanguageEntry": "LocaleEntry"},
))
# "What's new" from the shared module (vendor/nexwasneu): the texts of every version in the package (whatsnew/), so the
# image carries them; the banner after an update, the row on "About" and the history ask these routes.
nexwasneu.configure(nexwasneu.AppConfig(app_name="nexnotes", version=lambda: __version__,
                                        folder=Path(__file__).parent / "whatsnew", languages=("de", "en")))
app.include_router(wasneu_api.router(viewer=whats_new_viewer))
# The shared module teilen (1.3.0): the dialog "Teilen" of the page and of the app, under /api/sharing and
# /api/app/1/sharing (hello.features "shares"); the routes of before stay in routers/shares.py and app1_share.py.
teilen_store.configure()
app.include_router(shares_router.module_router("/api/sharing"))
app.include_router(shares_router.module_router("/api/app/1/sharing"))
# The shared module immich (NOTES-31): "Aus Immich" beside uploading, the cards under My account › Connections and
# Server › Connections; connecting only in the browser, the iPhone app reads and takes (hello.features "immich").
immich_store.configure()
app.include_router(immich_router.module_router("/api/immich", setup=True))
app.include_router(immich_router.module_router("/api/app/1/immich", setup=False))
app.include_router(api_v1.router)
app.include_router(api_v1_write.router)
# Notes for another nex app, only for a connection's token with notes.read (module verbinden 0.4.0).
app.include_router(api_v1_cards.router)
app.include_router(api_v1.docs_router)

# The shared sign-in module learns who it runs in before the first request (vendor/nexoidc).
oidc_store.configure()


@app.post("/share-target", include_in_schema=False)
def share_target() -> RedirectResponse:
    """The form of the share target (NOTES-23 AC-5) without a service worker in the browser to take it: nothing of it
    is read or kept, the page says that what was shared did not arrive. The service worker takes the form itself and
    keeps it in memory; a note is only made by the API, with a session and ``X-Nexnotes-Client``, after "Save". So a
    page of another site that sends this form changes nothing."""
    return RedirectResponse("/share?shared=lost", status_code=303)


#: The service worker and the manifest are asked anew each time: a new build is a new worker (NOTES-23).
_ALWAYS_ASKED = {"sw.js": "text/javascript", "manifest.webmanifest": "application/manifest+json"}
#: The mark of the start page: the one answer to a page the service worker may keep (``public/sw.js``). Pages the
#: server draws itself (a read link with a note in it) never carry it.
SHELL_HEADER = "X-Nexnotes-Shell"


def _mount_frontend(target: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.exists():
        return
    if (dist / "assets").is_dir():
        target.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    root = dist.resolve()
    start_page = index.resolve()

    @target.get("/{path:path}", include_in_schema=False, response_model=None)
    def spa(path: str) -> FileResponse | JSONResponse:
        if path == "api" or path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": detail("not_found", "Not found.")})
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and root in candidate.parents and candidate != start_page:
            if path in _ALWAYS_ASKED:
                return FileResponse(candidate, media_type=_ALWAYS_ASKED[path], headers={"Cache-Control": "no-cache"})
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache", SHELL_HEADER: "1"})


_mount_frontend(app, get_settings().frontend_dist)
