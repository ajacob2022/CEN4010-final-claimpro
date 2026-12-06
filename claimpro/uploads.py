"""Which file types each document accepts (FR-03)."""
from __future__ import annotations

from .models import DocType

MAX_BYTES = 10 * 1024 * 1024

_SCAN = ["pdf", "jpg", "jpeg", "png"]
_OFFICE = ["pdf", "doc", "docx"]

ALLOWED: dict[DocType, list[str]] = {
    DocType.BOL: _SCAN,
    DocType.POD: _SCAN,
    DocType.INVOICE: _OFFICE,
    DocType.PHOTOS: ["jpg", "jpeg", "png"],
    DocType.INSPECTION: _OFFICE,
    DocType.PACKING_LIST: _OFFICE + ["xls", "xlsx"],
}

# first bytes of each format, so a renamed file is refused
_SIGNATURES = {
    "pdf": b"%PDF-",
    "jpg": b"\xff\xd8\xff",
    "jpeg": b"\xff\xd8\xff",
    "png": b"\x89PNG\r\n\x1a\n",
    "doc": b"\xd0\xcf\x11\xe0",
    "xls": b"\xd0\xcf\x11\xe0",
    "docx": b"PK\x03\x04",
    "xlsx": b"PK\x03\x04",
}


def check_file(doc_type: DocType, filename: str, content: bytes) -> str | None:
    """Return why the file is not acceptable, or None if it is."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED[doc_type]:
        return f"{doc_type.value} must be one of: {', '.join(ALLOWED[doc_type])}"
    if not content:
        return "the file is empty"
    if len(content) > MAX_BYTES:
        return "the file is larger than 10 MB"
    if not content.startswith(_SIGNATURES[ext]):
        return f"the file is not really a {ext} file"
    return None
