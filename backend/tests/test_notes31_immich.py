"""NOTES-31 "Aus Immich": a photo or video of the person's own Immich becomes an attachment of a note the way an upload
does (module immich 0.1.1, ``services/immich_store.py``). The module's contract runs in ``tests/neximmich``; here what
is nexnotes' own: the way of ``POST /api/attachments`` (place and camera data, the view and the preview, videos), the
limit, the storage, locked notes, the copy that stays, the name from Immich, the right of konten 1.3.0, the account
that goes."""

from __future__ import annotations

import io
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Account
from app.models_attachments import Attachment
from app.models_immich import ImmichLink
from app.services import attachments, settings_service
from app.vendor.neximmich import client as immich_client
from tests.neximmich.fake_immich import Asset, FakeImmich, made_key, png

from .conftest import make_account, new_client
from .test_notes3 import new_note
from .test_notes10 import jpeg_with_secrets, needs_ffmpeg, upload

MB = 1024 * 1024


@pytest.fixture
def immich() -> Iterator[FakeImmich]:
    fake = FakeImmich()
    try:
        yield fake
    finally:
        fake.close()
        immich_client.forget()


@pytest.fixture(autouse=True)
def registered() -> None:
    attachments.register()


def _open(client: TestClient, immich: FakeImmich) -> None:
    answer = client.put("/api/immich/admin", json={"allowed": True, "address": immich.address})
    assert answer.status_code == 200, answer.text


def _connect(client: TestClient, immich: FakeImmich, *assets: Asset) -> str:
    key = made_key()
    immich.library(key, *assets)
    answer = client.put("/api/immich", json={"key": key})
    assert answer.status_code == 200 and answer.json()["state"] == "connected", answer.text
    return key


def _take(client: TestClient, asset: Asset, note_id: str, attachment_id: str | None = None) -> Any:
    target = {"note_id": note_id, "id": attachment_id or attachments.new_id()}
    return client.post(f"/api/immich/assets/{asset.id}/take", json={"form": "original", "target": target})


def _photo(data: bytes, name: str = "IMG_0001.JPG", mime: str = "image/jpeg") -> Asset:
    return Asset(taken="2026-11-20T10:00:00+00:00", original=data, name=name, mime=mime)


def test_notes31_ac1_the_operator_card_starts_off_and_every_account_may_use_immich(client, operator):
    admin = client.get("/api/immich/admin").json()
    assert admin == {"allowed": False, "address": "", "connected": 0, "keys_page": "", "check": None}
    with SessionLocal() as db:
        row = db.get(Account, operator.id)
        assert row is not None and row.immich_allowed is True
    from app.vendor import nexkonten

    assert nexkonten.manage.caps()["immich"] is True


def test_notes31_ac5_ac6_a_photo_goes_the_way_of_an_upload_without_place_and_camera(client, operator, immich):
    original = jpeg_with_secrets((96, 64))
    assert b"SecretCam" in original
    photo = _photo(original)
    _open(client, immich)
    _connect(client, immich, photo)
    note = new_note(client, title="Urlaub")
    taken = _take(client, photo, note["id"])
    assert taken.status_code == 201, taken.text
    row = taken.json()
    assert row["kind"] == "image" and row["note_id"] == note["id"] and row["name"] == "IMG_0001.JPG"
    assert row["thumb"] is True
    data = client.get(f"/api/attachments/{row['id']}/file").content
    assert b"SecretCam" not in data
    with Image.open(io.BytesIO(data)) as image:
        assert 0x8825 not in image.getexif() and 0x010F not in image.getexif()
    # The same file uploaded comes out the same: one way for both.
    uploaded = upload(client, note["id"], original, "IMG_0001.JPG")
    assert uploaded.status_code == 201
    assert client.get(f"/api/attachments/{uploaded.json()['id']}/file").content == data
    assert {key: row[key] for key in ("kind", "mime", "width", "height", "view", "thumb", "inline")} == {
        key: uploaded.json()[key] for key in ("kind", "mime", "width", "height", "view", "thumb", "inline")}


@needs_ffmpeg
def test_notes31_ac7_a_video_is_taken_as_an_uploaded_one_is(client, operator, immich, tmp_path: Path):
    target = tmp_path / "clip.mp4"
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i",  # type: ignore[list-item]
                    "testsrc=duration=1:size=160x120:rate=10", "-pix_fmt", "yuv420p", "-c:v", "libx264", str(target)],
                   check=True, capture_output=True, timeout=60)
    clip = Asset(taken="2026-11-20T10:00:00+00:00", type="VIDEO", original=target.read_bytes(), name="CLIP.MP4",
                 mime="video/mp4", duration="0:00:01.000000")
    _open(client, immich)
    _connect(client, immich, clip)
    note = new_note(client, title="Film")
    listed = client.get("/api/immich/timeline").json()["assets"]
    assert listed[0]["kind"] == "video" and listed[0]["duration_ms"] == 1000
    taken = _take(client, clip, note["id"])
    assert taken.status_code == 201, taken.text
    uploaded = upload(client, note["id"], clip.original, "CLIP.MP4").json()
    assert taken.json()["kind"] == uploaded["kind"] == "video"
    assert taken.json()["duration_ms"] == uploaded["duration_ms"]


def test_notes31_ac10_a_photo_keeps_its_name_from_immich_never_immich_s_id(client, operator, immich):
    """immich 0.1.1: the attachment is named as the photo is in Immich (``originalFileName``); a photo Immich knows only
    by its id is named after when it was taken, never ``072a6a4c-889f-…``."""
    named = _photo(png(40, 30), "IMG_1234.PNG", "image/png")
    nameless = _photo(png(40, 30), "", "image/png")
    nameless.name = f"{nameless.id}.PNG"
    _open(client, immich)
    _connect(client, immich, named, nameless)
    listed = {entry["id"]: entry["name"] for entry in client.get("/api/immich/timeline").json()["assets"]}
    assert listed == {named.id: "IMG_1234.PNG", nameless.id: "IMG_20261120_100000.PNG"}
    note = new_note(client, title="Namen")
    for asset, name in ((named, "IMG_1234.PNG"), (nameless, "IMG_20261120_100000.PNG")):
        row = _take(client, asset, note["id"]).json()
        assert row["name"] == name
        assert client.get(f"/api/attachments/{row['id']}").json()["name"] == name
        with SessionLocal() as db:
            assert db.scalar(select(Attachment.name).where(Attachment.id == row["id"])) == name
        assert nameless.id[:8] not in row["name"]


def test_notes31_ac8_the_copy_stays_when_immich_is_gone_or_disconnected(client, operator, immich):
    photo = _photo(png(40, 30), "Strand.png", "image/png")
    _open(client, immich)
    _connect(client, immich, photo)
    note = new_note(client, title="Strand")
    row = _take(client, photo, note["id"]).json()
    assert client.delete("/api/immich").json()["state"] == "none"
    immich.close()
    assert client.get(f"/api/attachments/{row['id']}/file").status_code == 200


def test_notes31_ac9_the_iphone_app_hears_of_immich(client, operator, immich):
    from .test_notes24 import pairing, pickup

    answer = pickup(client, pairing(client), "iPhone")
    device = TestClient(client.app, base_url="http://testserver", headers={"Authorization": f"Bearer {answer.json()['token']}"})
    assert "immich" in device.get("/api/app/1/hello").json()["features"]
    assert device.get("/api/app/1/immich").json()["state"] == "off"
    assert device.put("/api/app/1/immich", json={"key": made_key()}).status_code == 405


def test_notes31_ec1_larger_than_the_operator_allows_loads_nothing(client, operator, immich):
    big = Asset(taken="2026-11-20T10:00:00+00:00", original=png(20, 20), size=3 * MB)
    _open(client, immich)
    _connect(client, immich, big)
    with SessionLocal() as db:
        settings_service.save(db, {"upload_max_mb": 2})
    assert client.get("/api/immich").json()["picker"]["limit"] == 2 * MB
    refused = _take(client, big, new_note(client, title="Groß")["id"])
    assert refused.status_code == 413
    assert refused.json()["detail"] == {"code": "immich_over_limit", "message": "The file is larger than this app takes.",
                                        "size": 3 * MB, "limit": 2 * MB}
    assert immich.calls("/original") == 0


def test_notes31_ec2_a_full_storage_takes_nothing_and_loads_nothing(client, operator, immich):
    photo = _photo(png(40, 30), "a.png", "image/png")
    _open(client, immich)
    _connect(client, immich, photo)
    note = new_note(client, title="Voll")
    with SessionLocal() as db:
        row = db.get(Account, operator.id)
        assert row is not None
        row.storage_limit = 1
        db.commit()
    refused = _take(client, photo, note["id"])
    assert refused.status_code == 507 and refused.json()["detail"]["code"] == "storage_limit_reached"
    assert immich.calls("/original") == 0


def test_notes31_ec3_a_note_one_may_not_write_takes_nothing(client, operator, immich):
    photo = _photo(png(40, 30), "a.png", "image/png")
    _open(client, immich)
    note = new_note(client, title="Nicht deins")
    kim = make_account("kim")
    with new_client(kim) as browser:
        _connect(browser, immich, photo)
        refused = _take(browser, photo, note["id"])
        assert refused.status_code == 404 and refused.json()["detail"]["code"] == "not_found"
    assert immich.calls("/original") == 0
    with SessionLocal() as db:
        assert db.scalar(select(Attachment).where(Attachment.note_id == note["id"])) is None


def test_notes31_ec3_a_locked_note_takes_nothing_from_immich(client, operator, immich):
    from app.models import Note

    photo = _photo(png(40, 30), "a.png", "image/png")
    _open(client, immich)
    _connect(client, immich, photo)
    note = new_note(client, title="Geheim")
    with SessionLocal() as db:
        row = db.get(Note, note["id"])
        assert row is not None
        row.locked = True
        db.commit()
    refused = _take(client, photo, note["id"])
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "note_locked"
    assert immich.calls("/original") == 0


def test_notes31_ec6_the_same_block_taken_twice_stays_one_attachment(client, operator, immich):
    photo = _photo(png(40, 30), "a.png", "image/png")
    _open(client, immich)
    _connect(client, immich, photo)
    note = new_note(client, title="Doppelt")
    same = attachments.new_id()
    first = _take(client, photo, note["id"], same)
    again = _take(client, photo, note["id"], same)
    assert first.status_code == 201 and again.status_code in (200, 201)
    assert first.json()["id"] == again.json()["id"] == same
    with SessionLocal() as db:
        assert len(db.scalars(select(Attachment).where(Attachment.note_id == note["id"])).all()) == 1


def test_notes31_ec7_the_connection_goes_with_its_account(client, operator, immich):
    _open(client, immich)
    kim = make_account("kim")
    with new_client(kim) as browser:
        _connect(browser, immich, _photo(png(10, 10), "a.png", "image/png"))
    with SessionLocal() as db:
        assert db.get(ImmichLink, kim.id) is not None
        row = db.get(Account, kim.id)
        assert row is not None
        db.delete(row)
        db.commit()
        assert db.get(ImmichLink, kim.id) is None
