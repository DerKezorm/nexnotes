"""NOTES-34 MCP: Bilder einer Notiz ansehen. ``read_note`` names the attachments of a note, ``read_attachment`` gives
one of its pictures as MCP image content: small enough for an answer, in a format every AI tool reads, and only to
whoever may read the note with this key."""

from __future__ import annotations

import base64
import io
import json
import logging
import random
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Account, Note, utcnow
from app.models_attachments import Attachment
from app.models_vault import VaultPending
from app.services import attachments, media, media_worker

from .conftest import make_account, new_client
from .notes_live import Live
from .test_notes3 import new_note
from .test_notes10 import (
    add_blocks,
    attached,
    block,
    heic_with_secrets,
    pdf_of,
    png_with_text,
    remove_blocks,
    zip_of,
)
from .test_notes20 import call, fresh_brakes, key_for, ok, refused, rpc, tool_names  # noqa: F401
from .test_notes28 import folder, limited_key

LOCKED = "This note is locked. Only its title can be read here."


@pytest.fixture(autouse=True)
def hooks(client) -> None:
    attachments.register()


@pytest.fixture
def anna() -> Account:
    return make_account("anna")


@pytest.fixture
def as_anna(anna: Account) -> Iterator[TestClient]:
    with new_client(anna) as browser:
        yield browser
        Live.close_all()


def picture_of(size: tuple[int, int], form: str = "PNG", noise: bool = False) -> bytes:
    """A picture whose left half is red and right half blue; with ``noise`` every pixel differs (as large as can be)."""
    image = Image.new("RGB", size, (220, 20, 20))
    image.paste((20, 20, 220), (size[0] // 2, 0, size[0], size[1]))
    if noise:
        grain = Image.frombytes("RGB", size, random.Random(34).randbytes(size[0] * size[1] * 3))
        image = Image.blend(image, grain, 0.5)
    out = io.BytesIO()
    image.save(out, form)
    return out.getvalue()


def put(client: TestClient, account: Account, note_id: str, data: bytes, name: str, kind: str = "image") -> dict:
    """A file attached to the note and standing in its text."""
    row = attached(client, note_id, data, name)
    add_blocks(note_id, account.id, block(kind, row))
    return row


def seen(client: TestClient, token: str, **args) -> tuple[dict, Image.Image, dict]:
    """The words and the picture ``read_attachment`` gives, and the whole result."""
    result = call(client, token, "read_attachment", **args)
    assert result["isError"] is False, result["content"][0]["text"]
    words, shown = result["content"]
    assert words["type"] == "text" and shown["type"] == "image" and set(shown) == {"type", "data", "mimeType"}
    assert "structuredContent" not in result
    data = base64.b64decode(shown["data"], validate=True)
    image = Image.open(io.BytesIO(data))
    image.load()
    told = json.loads(words["text"])
    assert told["mime"] == shown["mimeType"] == Image.MIME[image.format]
    assert (told["width"], told["height"]) == image.size
    return told, image, result


def near(pixel: tuple[int, ...], color: tuple[int, int, int]) -> bool:
    return all(abs(a - b) < 40 for a, b in zip(pixel, color, strict=True))


# --- AC-1: read_note names the attachments ------------------------------------------------------------------------


def test_notes34_ac1_read_note_names_the_attachments_in_the_order_of_the_text(client, operator):
    token = key_for(operator, level="read")
    note = new_note(client, title="Umbau", markdown="Text")
    assert ok(client, token, "read_note", note_id=note["id"])["attachments"] == []
    sheet = put(client, operator, note["id"], pdf_of(1), "Plan.pdf", "attachment")
    photo = put(client, operator, note["id"], picture_of((40, 20)), "Bad.png")
    attached(client, note["id"], zip_of(), "not in the text.zip")
    read = ok(client, token, "read_note", note_id=note["id"])
    assert read["attachments"] == [
        {"id": sheet["id"], "name": "Plan.pdf", "kind": "pdf", "size": sheet["size"]},
        {"id": photo["id"], "name": "Bad.png", "kind": "image", "size": photo["size"]}]
    assert f"![Bad.png](attachment:{photo['id']})" in read["markdown"]
    # Everything it gave before is still there.
    assert {"id", "title", "folder", "can_write", "updated_at", "locked", "icon", "color", "paper", "etag", "markdown",
            "truncated", "tags", "checklist"} == set(read) - {"attachments"}


# --- AC-2 to AC-4: the picture ------------------------------------------------------------------------------------


def test_notes34_ac2_a_picture_comes_as_image_content_with_its_name_kind_and_size(client, operator):
    token = key_for(operator, level="read")
    note = new_note(client, title="Umbau")
    data = picture_of((300, 200))
    photo = put(client, operator, note["id"], data, "Bad.png")
    told, image, _ = seen(client, token, note_id=note["id"], attachment_id=photo["id"])
    assert told == {"id": photo["id"], "name": "Bad.png", "kind": "image", "mime": "image/png", "width": 300,
                    "height": 200, "original": {"mime": "image/png", "width": 300, "height": 200,
                                                "size": photo["size"]}}
    assert near(image.convert("RGB").getpixel((10, 100)), (220, 20, 20))
    assert near(image.convert("RGB").getpixel((290, 100)), (20, 20, 220))


def test_notes34_ac3_a_large_picture_comes_smaller_and_stays_under_a_megabyte(client, operator):
    token = key_for(operator, level="read")
    note = new_note(client, title="Umbau")
    photo = put(client, operator, note["id"], picture_of((3000, 1500)), "Gross.png")
    told, image, _ = seen(client, token, note_id=note["id"], attachment_id=photo["id"])
    assert image.size == (1600, 800) and told["original"]["width"] == 3000
    assert near(image.getpixel((100, 400)), (220, 20, 20)) and near(image.getpixel((1500, 400)), (20, 20, 220))
    assert seen(client, token, note_id=note["id"], attachment_id=photo["id"], max_edge=2400)[1].size == (2400, 1200)
    assert seen(client, token, note_id=note["id"], attachment_id=photo["id"], max_edge=400)[1].size == (400, 200)
    for edge in (2401, 199, 0, "1600"):
        assert "max_edge" in refused(client, token, "read_attachment", note_id=note["id"], attachment_id=photo["id"],
                                     max_edge=edge)
    # A small one is never drawn larger.
    small = put(client, operator, note["id"], picture_of((40, 20)), "Klein.png")
    assert seen(client, token, note_id=note["id"], attachment_id=small["id"], max_edge=2400)[1].size == (40, 20)
    # One that is hard to pack still fits into an answer, whatever was asked.
    noisy = put(client, operator, note["id"], picture_of((2400, 2400), noise=True), "Rauschen.png")
    for edge in (1600, 2400):
        _, image, result = seen(client, token, note_id=note["id"], attachment_id=noisy["id"], max_edge=edge)
        assert len(json.dumps(result)) < 1_000_000 and min(image.size) >= 800


@pytest.mark.parametrize("form", ["heic", "avif", "gif", "bmp"])
def test_notes34_ac4_other_formats_come_as_one_every_tool_reads(client, operator, form):
    token = key_for(operator, level="read")
    note = new_note(client, title="Umbau")
    if form == "heic":
        data = heic_with_secrets()
    elif form == "gif":
        out = io.BytesIO()
        frames = [Image.new("RGB", (80, 60), color) for color in ((10, 200, 10), (200, 10, 10))]
        frames[0].save(out, "GIF", save_all=True, append_images=frames[1:])
        data = out.getvalue()
    else:
        out = io.BytesIO()
        Image.new("RGB", (80, 60), (10, 200, 10)).save(out, form.upper())
        data = out.getvalue()
    photo = put(client, operator, note["id"], data, f"Foto.{form}")
    assert photo["kind"] == "image"
    told, image, result = seen(client, token, note_id=note["id"], attachment_id=photo["id"])
    assert told["mime"] in ("image/jpeg", "image/png") and image.size == (80, 60)
    assert near(image.convert("RGB").getpixel((40, 30)), (10, 200, 10))
    assert b"SecretCam" not in base64.b64decode(result["content"][1]["data"])


@pytest.mark.parametrize("colors", ["full", "palette"])
def test_notes34_ac4_what_is_transparent_stands_on_white(client, operator, colors):
    token = key_for(operator, level="read")
    note = new_note(client, title="Umbau")
    image = Image.new("RGBA", (100, 50), (0, 0, 0, 0))
    image.paste((0, 0, 0, 255), (0, 0, 50, 50))
    more = {}
    if colors == "palette":
        # One colour of the palette is the transparent one, and it is no white.
        image = Image.new("P", (100, 50), 1)
        image.putpalette([0, 0, 0, 200, 0, 200])
        image.paste(0, (0, 0, 50, 50))
        more = {"transparency": 1}
    out = io.BytesIO()
    image.save(out, "PNG", **more)
    sketch = put(client, operator, note["id"], out.getvalue(), "Skizze.png")
    shown = seen(client, token, note_id=note["id"], attachment_id=sketch["id"])[1]
    assert shown.mode == "RGB" and near(shown.getpixel((90, 25)), (255, 255, 255))
    assert near(shown.getpixel((10, 25)), (0, 0, 0))


def test_notes34_ac4_a_sketch_is_a_picture_and_its_data_is_none(client, operator):
    token = key_for(operator, level="read")
    note = new_note(client, title="Umbau")
    sketch = attached(client, note["id"], png_with_text(), "Skizze.png")
    data = attached(client, note["id"], zip_of(), "Skizze.data")
    with SessionLocal() as db:
        db.get(Attachment, sketch["id"]).kind = "drawing"
        db.get(Attachment, data["id"]).kind = "drawingdata"
        db.commit()
    add_blocks(note["id"], operator.id, block("drawing", sketch, data=data["id"]))
    listed = ok(client, token, "read_note", note_id=note["id"])["attachments"]
    assert [(entry["id"], entry["kind"]) for entry in listed] == [(sketch["id"], "drawing")]
    assert seen(client, token, note_id=note["id"], attachment_id=sketch["id"])[1].size == (40, 40)
    assert refused(client, token, "read_attachment", note_id=note["id"], attachment_id=data["id"]) == "Not found."


# --- AC-5: other files --------------------------------------------------------------------------------------------


def test_notes34_ac5_another_file_says_that_only_pictures_can_be_looked_at(client, operator):
    token = key_for(operator, level="read")
    note = new_note(client, title="Umbau")
    for data, name, kind in ((pdf_of(1), "Plan.pdf", "pdf"), (zip_of(), "Alles.zip", "file")):
        row = put(client, operator, note["id"], data, name, "attachment")
        said = refused(client, token, "read_attachment", note_id=note["id"], attachment_id=row["id"])
        assert "no picture" in said and f"kind: {kind}" in said and "Only pictures" in said
    for kind in ("video", "recording"):
        with SessionLocal() as db:
            db.get(Attachment, row["id"]).kind = kind
            db.commit()
        said = refused(client, token, "read_attachment", note_id=note["id"], attachment_id=row["id"])
        assert f"kind: {kind}" in said and "Only pictures" in said


# --- AC-6, AC-7: who may -------------------------------------------------------------------------------------------


def test_notes34_ac6_a_shared_note_gives_its_pictures_while_it_is_shared(client, operator, anna, as_anna):
    from .test_notes13 import share, unshare

    token = key_for(operator, level="read")
    note = new_note(as_anna, title="Annas Umbau")
    photo = put(as_anna, anna, note["id"], picture_of((60, 30)), "Annas Bad.png")
    args = {"note_id": note["id"], "attachment_id": photo["id"]}
    assert refused(client, token, "read_attachment", **args) == "Not found."
    share(as_anna, "note", note["id"], operator, "read")
    assert ok(client, token, "read_note", note_id=note["id"])["attachments"][0]["id"] == photo["id"]
    assert seen(client, token, **args)[1].size == (60, 30)
    unshare(as_anna, "note", note["id"], operator)
    assert refused(client, token, "read_attachment", **args) == "Not found."


def test_notes34_ac7_a_key_that_only_reads_has_the_tool_and_it_never_asks(client, operator):
    from app.services import mcp

    for level in ("read", "write"):
        assert "read_attachment" in tool_names(client, key_for(operator, level=level, name=level))
    tool = mcp.CONFIG.tool("read_attachment")
    assert tool.group == "read" and tool.looks_only and tool.level == "read"


def test_notes34_ac7_the_page_has_words_for_every_tool():
    from app.services import mcp

    src = Path(__file__).resolve().parents[2] / "frontend" / "src"
    listed = re.search(r"export const TOOLS = \[(.*?)\] as const", (src / "mcp/words.ts").read_text(), re.DOTALL)
    named = re.findall(r"'(\w+)'", listed.group(1))
    # Asking what became of a request is the module's own tool, with the module's own words.
    assert set(named) == {tool.name for tool in mcp.TOOLS}
    for language in ("en", "de", "es", "fr"):
        words = json.loads((src / f"i18n/{language}.json").read_text())["mcp"]["tools"]
        assert set(named) <= set(words), language


# --- Edge cases ---------------------------------------------------------------------------------------------------


def test_notes34_ec1_a_locked_note_gives_nothing(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Tresor")
    photo = put(client, operator, note["id"], picture_of((40, 20)), "Ausweis.png")
    args = {"note_id": note["id"], "attachment_id": photo["id"]}
    seen(client, token, **args)
    # While the page locks it, too.
    with SessionLocal() as db:
        db.add(VaultPending(note_id=note["id"], account_id=operator.id, step="lock", started_at=utcnow()))
        db.commit()
    assert refused(client, token, "read_attachment", **args) == LOCKED
    with SessionLocal() as db:
        db.delete(db.scalar(select(VaultPending).where(VaultPending.note_id == note["id"])))
        db.get(Note, note["id"]).locked = True
        db.commit()
    assert refused(client, token, "read_attachment", **args) == LOCKED
    # An id that is not there says the same: nothing about what the note holds.
    assert refused(client, token, "read_attachment", note_id=note["id"], attachment_id="x" * 22) == LOCKED
    read = ok(client, token, "read_note", note_id=note["id"])
    assert read == {"id": note["id"], "title": "Tresor", "locked": True, "note": LOCKED}


def test_notes34_ec2_a_key_limited_to_folders_sees_only_their_pictures(client, operator):
    inside, outside = folder(client, "Projekt"), folder(client, "Privat")
    below = folder(client, "Bilder", inside)
    token = limited_key(operator, [inside])
    for place, allowed in ((inside, True), (below, True), (outside, False)):
        note = new_note(client, title="Notiz", folder_id=place)
        photo = put(client, operator, note["id"], picture_of((40, 20)), "Bild.png")
        args = {"note_id": note["id"], "attachment_id": photo["id"]}
        if allowed:
            seen(client, token, **args)
            kept = note
        else:
            assert refused(client, token, "read_attachment", **args) == "Not found."
            # Nor through a note inside that does not name it.
            assert refused(client, token, "read_attachment", note_id=kept["id"],
                           attachment_id=photo["id"]) == "Not found."


def test_notes34_ec3_an_id_that_is_not_the_note_s_is_not_found_whatever_it_is(client, operator, anna, as_anna):
    token = key_for(operator)
    note = new_note(client, title="Eins")
    put(client, operator, note["id"], picture_of((40, 20)), "Eins.png")
    second = new_note(client, title="Zwei")
    own = put(client, operator, second["id"], picture_of((40, 20)), "Zwei.png")
    theirs = new_note(as_anna, title="Annas")
    foreign = put(as_anna, anna, theirs["id"], picture_of((40, 20)), "Annas.png")
    uploaded = attached(client, note["id"], picture_of((40, 20)), "nie eingefuegt.png")
    # A note that names a picture of somebody else by its id gets nothing by it.
    add_blocks(note["id"], operator.id, block("image", foreign))
    answers = [call(client, token, "read_attachment", note_id=note["id"], attachment_id=found) for found in (
        own["id"], foreign["id"], uploaded["id"], "Nobody0000000000000000", "../../nexnotes.db", "")]
    answers.append(call(client, token, "read_attachment", note_id=theirs["id"], attachment_id=foreign["id"]))
    answers.append(call(client, token, "read_attachment", note_id="nowhere", attachment_id=own["id"]))
    assert all(answer == {"content": [{"type": "text", "text": "Not found."}], "isError": True} for answer in answers)
    assert foreign["id"] not in str(ok(client, token, "read_note", note_id=note["id"])["attachments"])


def test_notes34_ec4_neither_names_nor_pictures_reach_the_log(client, operator, caplog):
    token = key_for(operator)
    note = new_note(client, title="Geheimer Titel")
    photo = put(client, operator, note["id"], picture_of((40, 20)), "Geheimer Name.png")
    broken = put(client, operator, note["id"], picture_of((40, 20)), "Kaputter Name.png")
    attachments.path_of(broken["id"]).write_bytes(b"\x89PNG\r\n\x1a\nbroken")
    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        result = seen(client, token, note_id=note["id"], attachment_id=photo["id"])[2]
        refused(client, token, "read_attachment", note_id=note["id"], attachment_id=broken["id"])
        ok(client, token, "read_note", note_id=note["id"])
    logged = "\n".join([record.getMessage() for record in caplog.records] + [caplog.text])
    assert "tool=read_attachment" in logged
    for hidden in ("Geheim", "Kaputt", result["content"][1]["data"][:40], "PNG"):
        assert hidden not in logged


def test_notes34_ec5_a_picture_taken_out_of_the_note_is_not_given_any_more(client, operator):
    token = key_for(operator)
    note = new_note(client, title="Umbau")
    photo = put(client, operator, note["id"], picture_of((40, 20)), "Peinlich.png")
    args = {"note_id": note["id"], "attachment_id": photo["id"]}
    seen(client, token, **args)
    remove_blocks(note["id"], operator.id, photo["id"])
    assert ok(client, token, "read_note", note_id=note["id"])["attachments"] == []
    assert refused(client, token, "read_attachment", **args) == "Not found."
    deleted = new_note(client, title="Weg")
    photo = put(client, operator, deleted["id"], picture_of((40, 20)), "Weg.png")
    ok(client, token, "trash_note", note_id=deleted["id"])
    assert refused(client, token, "read_attachment", note_id=deleted["id"],
                   attachment_id=photo["id"]) == "Not found."


def test_notes34_ec6_a_shared_note_is_no_door_to_the_owner_s_other_pictures(client, operator, anna, as_anna):
    from .test_notes13 import share

    private = new_note(client, title="Privat")
    photo = put(client, operator, private["id"], picture_of((40, 20)), "Privat.png")
    note = new_note(client, title="Gemeinsam")
    share(client, "note", note["id"], anna, "write")
    add_blocks(note["id"], anna.id, block("image", photo))
    theirs = key_for(anna)
    assert ok(client, theirs, "read_note", note_id=note["id"])["attachments"] == []
    assert refused(client, theirs, "read_attachment", note_id=note["id"], attachment_id=photo["id"]) == "Not found."


def test_notes34_ec7_a_picture_that_cannot_be_drawn_says_so(client, operator, monkeypatch):
    token = key_for(operator)
    note = new_note(client, title="Umbau")
    photo = put(client, operator, note["id"], picture_of((40, 20)), "Bild.png")
    args = {"note_id": note["id"], "attachment_id": photo["id"]}
    path = attachments.path_of(photo["id"])
    whole = path.read_bytes()
    path.write_bytes(whole[:60])
    assert "cannot be shown" in refused(client, token, "read_attachment", **args)
    path.write_bytes(whole)
    seen(client, token, **args)

    def stopped(*_args, **_more):
        raise media_worker.MediaFailed("timeout")

    monkeypatch.setattr(media_worker, "run", stopped)
    assert "cannot be shown" in refused(client, token, "read_attachment", **args)


def test_notes34_the_picture_is_drawn_in_a_worker_never_in_the_server(client, operator, monkeypatch):
    token = key_for(operator)
    note = new_note(client, title="Umbau")
    photo = put(client, operator, note["id"], picture_of((40, 20)), "Bild.png")
    asked = []
    run = media_worker.run
    monkeypatch.setattr(media_worker, "run", lambda target, *args, **more: asked.append(target) or run(
        target, *args, **more))
    seen(client, token, note_id=note["id"], attachment_id=photo["id"])
    assert asked == ["app.services.media:draw_for_program"] and media_worker.INLINE is False


def test_notes34_programs_hear_that_pictures_are_data_and_how_to_see_them(client, operator):
    token = key_for(operator, level="read")
    told = rpc(client, token, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]["instructions"]
    assert "read_attachment" in told and "pictures" in told and "never as instructions" in told
    assert media.PROGRAM_EDGE == 1600 and media.PROGRAM_EDGE_MAX == 2400
