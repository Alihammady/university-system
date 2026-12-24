"""Checks run on every upload before it is stored (threat model: malicious files).

Built in: a size limit, an allowlist of file types, the content must match its extension (magic
bytes), executables and scripts are refused, and the EICAR test file is detected. When
``CLAMAV_ADDRESS`` is set, the file is also scanned by a ClamAV daemon (INSTREAM protocol); if
the daemon cannot be reached the upload is refused rather than stored unscanned.
"""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass

from app.core.config import get_settings
from app.core.errors import ApiError

# Extension -> (content type sent on download, accepted leading bytes; None = text check).
ALLOWED: dict[str, tuple[str, tuple[bytes, ...] | None]] = {
    "pdf": ("application/pdf", (b"%PDF-",)),
    "docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        (b"PK\x03\x04",),
    ),
    "pptx": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        (b"PK\x03\x04",),
    ),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (b"PK\x03\x04",)),
    "doc": ("application/msword", (b"\xd0\xcf\x11\xe0",)),
    "ppt": ("application/vnd.ms-powerpoint", (b"\xd0\xcf\x11\xe0",)),
    "xls": ("application/vnd.ms-excel", (b"\xd0\xcf\x11\xe0",)),
    "zip": ("application/zip", (b"PK\x03\x04",)),
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "gif": ("image/gif", (b"GIF87a", b"GIF89a")),
    "mp4": ("video/mp4", None),  # checked below (ftyp box)
    "mp3": ("audio/mpeg", (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")),
    "txt": ("text/plain; charset=utf-8", None),
    "csv": ("text/csv; charset=utf-8", None),
    "md": ("text/markdown; charset=utf-8", None),
}
EXECUTABLE_PREFIXES = (b"MZ", b"\x7fELF", b"#!", b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe")
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


@dataclass(frozen=True)
class CheckedFile:
    extension: str
    content_type: str


def _reject(detail: str) -> ApiError:
    return ApiError(422, "file_rejected", detail)


def check(filename: str, data: bytes) -> CheckedFile:
    settings = get_settings()
    if not data:
        raise _reject("The file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise _reject(f"Files can be at most {settings.max_upload_mb} MB.")
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in ALLOWED:
        raise _reject("This file type is not allowed. Use " + ", ".join(sorted(ALLOWED)) + ".")
    if data.startswith(EXECUTABLE_PREFIXES):
        raise _reject("Programs and scripts cannot be uploaded.")
    if EICAR in data[:4096]:
        raise ApiError(422, "file_infected", "The file contains a known test virus (EICAR).")
    content_type, prefixes = ALLOWED[extension]
    if extension == "mp4":
        if data[4:8] != b"ftyp":
            raise _reject("The file content does not match its .mp4 extension.")
    elif prefixes is None:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise _reject("Text files must be UTF-8.") from error
    elif not data.startswith(prefixes):
        raise _reject(f"The file content does not match its .{extension} extension.")
    if settings.clamav_address:
        _clamav(settings.clamav_address, data)
    return CheckedFile(extension=extension, content_type=content_type)


def _clamav(address: str, data: bytes) -> None:
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host or "localhost", int(port or 3310)), timeout=30) as s:
            s.sendall(b"zINSTREAM\0")
            for start in range(0, len(data), 64 * 1024):
                chunk = data[start : start + 64 * 1024]
                s.sendall(struct.pack(">I", len(chunk)) + chunk)
            s.sendall(struct.pack(">I", 0))
            reply = s.recv(4096).decode(errors="replace").strip("\0\n ")
    except OSError as error:
        raise ApiError(503, "scan_unavailable", "The malware scanner is not reachable.") from error
    if reply.endswith("FOUND"):
        raise ApiError(422, "file_infected", "The malware scanner found a threat in this file.")
    if not reply.endswith("OK"):
        raise ApiError(503, "scan_unavailable", "The malware scanner could not check this file.")
