"""Checks for defect evidence: PNG screenshots and UTF-8 text log excerpts.

Only these two kinds are accepted (ADR 0023). A PNG is recognised by its signature and IHDR
chunk, never by the file name or the browser's content type, and its size is bounded so a
small file can't claim a huge canvas. Logs must be UTF-8 text without NUL bytes.
"""

import hashlib
import re
import struct
from dataclasses import dataclass

from testforge.models import AttachmentKind

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_SIDE = 10_000
MAX_LOG_BYTES = 64 * 1024
MAX_ATTACHMENTS = 10
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")


class EvidenceError(ValueError):
    pass


@dataclass(frozen=True)
class Evidence:
    kind: AttachmentKind
    filename: str
    data: bytes
    sha256: str
    width: int | None = None
    height: int | None = None


def safe_filename(name: str, kind: AttachmentKind) -> str:
    base = _SAFE_NAME.sub("_", name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]).strip(" .")[:150]
    extension = ".png" if kind == AttachmentKind.IMAGE else ".log"
    if not base:
        base = "screenshot" if kind == AttachmentKind.IMAGE else "log"
    if kind == AttachmentKind.IMAGE and not base.lower().endswith(".png"):
        base += extension
    if kind == AttachmentKind.LOG and not base.lower().endswith((".log", ".txt")):
        base += extension
    return base


def png_size(data: bytes) -> tuple[int, int]:
    """Width and height from the IHDR chunk; raise EvidenceError if this isn't a PNG."""
    if not data.startswith(PNG_SIGNATURE) or data[12:16] != b"IHDR":
        raise EvidenceError("Images must be PNG files.")
    if len(data) < 24:
        raise EvidenceError("Images must contain IHDR dimensions.")
    width, height = struct.unpack(">II", data[16:24])
    if not (0 < width <= MAX_IMAGE_SIDE and 0 < height <= MAX_IMAGE_SIDE):
        raise EvidenceError(f"Images can be at most {MAX_IMAGE_SIDE} pixels on each side.")
    return width, height


def classify(filename: str, data: bytes) -> Evidence:
    """Accept a PNG screenshot or a text log excerpt, or raise EvidenceError."""
    if not data:
        raise EvidenceError("The file is empty.")
    digest = hashlib.sha256(data).hexdigest()
    if data.startswith(PNG_SIGNATURE):
        if len(data) > MAX_IMAGE_BYTES:
            raise EvidenceError("Screenshots can be at most 5 MB.")
        width, height = png_size(data)
        name = safe_filename(filename, AttachmentKind.IMAGE)
        return Evidence(AttachmentKind.IMAGE, name, data, digest, width, height)
    if len(data) > MAX_LOG_BYTES:
        raise EvidenceError("Log excerpts can be at most 64 KB. Keep the lines around the error.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise EvidenceError("Attach a PNG screenshot or a UTF-8 text log.") from None
    if "\x00" in text:
        raise EvidenceError("Attach a PNG screenshot or a UTF-8 text log.")
    return Evidence(AttachmentKind.LOG, safe_filename(filename, AttachmentKind.LOG), data, digest)
