"""What a tool may return besides plain JSON data (since 1.3.0): its data with pictures. The program gets them as MCP
image content behind the text, so its model sees them. A tool without pictures returns its data as before."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_IMAGE = re.compile(r"image/[a-z0-9][a-z0-9.+-]{0,60}")


@dataclass(frozen=True)
class Image:
    """One picture as the program gets it. The tool makes it small enough for an answer and picks a format AI programs
    read (JPEG, PNG, WebP, GIF); the module passes the bytes on. They never stand in the ``repr``, so never in a log."""

    data: bytes = field(repr=False)
    mime: str

    def __post_init__(self) -> None:
        if not isinstance(self.data, bytes) or not self.data:
            raise ValueError("an image needs its bytes")
        if not isinstance(self.mime, str) or not _IMAGE.fullmatch(self.mime):
            raise ValueError(f"not the type of an image: {self.mime!r}")


@dataclass(frozen=True)
class Answer:
    """A tool's data (JSON-able, as a tool returns it without pictures) and the pictures that go with it."""

    value: Any
    images: tuple[Image, ...] = ()


def data_of(found: Any) -> Any:
    """What a tool returned without its pictures."""
    return found.value if isinstance(found, Answer) else found
