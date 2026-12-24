"""File materials: upload checks, storage and download access (app/core/scanning.py)."""

from __future__ import annotations

import pytest

from app.core.config import get_settings
from tests.api.test_lms import course

pytestmark = pytest.mark.asyncio(loop_scope="function")

PDF = b"%PDF-1.4\n% test document\n1 0 obj << >> endobj\n%%EOF\n"
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


@pytest.fixture(autouse=True)
def storage_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "storage_dir", tmp_path)
    return tmp_path


async def upload(client, section, name: str, data: bytes, title: str = "Slides"):
    return await client.post(
        f"/sections/{section}/materials/upload",
        data={"title": title},
        files={"file": (name, data, "application/octet-stream")},
    )


async def test_upload_and_download(api, storage_dir) -> None:
    instructor, section, student, _ = await course(api)
    created = await upload(instructor, section, "../../week 1 — slides.pdf", PDF)
    assert created.status_code == 201, created.text
    material = created.json()["id"]
    assert created.json()["filename"] == "week 1 — slides.pdf"  # no path segments kept
    assert any(storage_dir.rglob("*")), "the file is stored under STORAGE_DIR"

    listed = (await student.get(f"/sections/{section}/materials")).json()["items"]
    row = next(m for m in listed if m["id"] == material)
    assert row["kind"] == "file" and row["size_bytes"] == len(PDF)

    download = await student.get(f"/materials/{material}/download")
    assert download.status_code == 200 and download.content == PDF
    assert download.headers["content-type"].startswith("application/pdf")
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["x-content-type-options"] == "nosniff"

    outsider = await api("stu_good_standing")
    assert (await outsider.get(f"/materials/{material}/download")).status_code == 403
    assert (await upload(student, section, "x.pdf", PDF)).status_code == 403
    other = await api("dh_cs")
    assert (await upload(other, section, "x.pdf", PDF)).status_code == 403


async def test_unsafe_files_are_refused(api, monkeypatch) -> None:
    instructor, section, _, _ = await course(api)
    cases = {
        "program disguised as pdf": ("notes.pdf", b"MZ\x90\x00 fake program", "file_rejected"),
        "content does not match": ("photo.png", PDF, "file_rejected"),
        "type not allowed": ("tool.exe", b"anything", "file_rejected"),
        "script": ("run.txt", b"#!/bin/sh\necho hi\n", "file_rejected"),
        "test virus": ("readme.txt", EICAR, "file_infected"),
        "empty": ("empty.pdf", b"", "file_rejected"),
    }
    for label, (name, data, code) in cases.items():
        response = await upload(instructor, section, name, data)
        assert (response.status_code, response.json()["code"]) == (422, code), label

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = await upload(instructor, section, "big.pdf", PDF + b"0" * (1024 * 1024 + 1))
    assert big.json()["code"] == "file_rejected"
