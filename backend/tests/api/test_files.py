"""Uploaded files: course materials and assignment submissions. Upload checks, storage and
download access (app/core/scanning.py)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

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


# --- Assignment submissions with files ---------------------------------------------------------


async def assignment(instructor, section, **fields) -> str:
    now = datetime.now(UTC)
    body = {"type": "assignment", "title": "Lab report", "max_points": 10,
            "due_at": (now + timedelta(days=5)).isoformat()} | fields  # fmt: skip
    created = await instructor.post(f"/sections/{section}/assessments", json=body)
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def hand_in(client, assessment, files, text: str | None = None):
    return await client.post(
        f"/assessments/{assessment}/submissions/upload",
        data={"text": text} if text is not None else {},
        files=[("files", (name, data, "application/octet-stream")) for name, data in files],
    )


async def test_students_attach_files_to_assignments(api, storage_dir) -> None:
    instructor, section, student, classmate = await course(api)
    work = await assignment(instructor, section, max_attempts=2)

    sent = await hand_in(
        student, work, [("C:\\lab\\report.pdf", PDF), ("data.csv", b"x,y\n1,2\n")], "See attached."
    )
    assert sent.status_code == 201, sent.text
    first = sent.json()
    assert first["status"] == "submitted" and first["late"] is False
    assert [f["filename"] for f in first["files"]] == ["report.pdf", "data.csv"]
    report = first["files"][0]["id"]
    assert any(p.is_file() for p in (storage_dir / "submissions").rglob("*"))

    # The student sees the files with the attempt; the instructor in the list and the detail.
    attempt = (await student.get(f"/assessments/{work}")).json()["attempts"][0]
    assert attempt["text"] == "See attached." and len(attempt["files"]) == 2
    listed = (await instructor.get(f"/assessments/{work}/submissions")).json()["items"]
    assert [len(s["files"]) for s in listed] == [2]
    detail = (await instructor.get(f"/submissions/{first['id']}")).json()
    assert detail["files"][0] == {"id": report, "filename": "report.pdf", "size_bytes": len(PDF)}

    # Only the student and the offering's instructors can download.
    for client in (student, instructor):
        download = await client.get(f"/submission-files/{report}/download")
        assert download.status_code == 200 and download.content == PDF
        assert download.headers["content-type"].startswith("application/pdf")
        assert download.headers["content-disposition"].startswith("attachment;")
        assert download.headers["x-content-type-options"] == "nosniff"
    assert (await classmate.get(f"/submission-files/{report}/download")).status_code == 404
    for outsider in ("stu_good_standing", "dh_cs", "adm_general"):
        refused = await (await api(outsider)).get(f"/submission-files/{report}/download")
        assert refused.status_code in (403, 404), outsider

    # The second attempt keeps its own files, without text; then no attempts are left.
    second = await hand_in(student, work, [("report v2.pdf", PDF)])
    assert second.status_code == 201, second.text
    attempts = (await student.get(f"/assessments/{work}")).json()["attempts"]
    assert [len(a["files"]) for a in attempts] == [2, 1] and attempts[1]["text"] is None
    assert (await hand_in(student, work, [("late.pdf", PDF)])).status_code == 409


async def test_submission_upload_rules(api) -> None:
    instructor, section, student, _ = await course(api)
    work = await assignment(instructor, section)

    def code(response):
        return response.status_code, response.json().get("code")

    # Refused files leave no submission behind.
    assert code(await hand_in(student, work, [("notes.pdf", b"MZ\x90\x00 fake")])) == (
        422,
        "file_rejected",
    )
    too_many = [(f"page{i}.pdf", PDF) for i in range(6)]
    assert code(await hand_in(student, work, too_many)) == (422, "validation_failed")
    assert (await hand_in(student, work, [], "Only text")).status_code == 422
    assert (await student.get(f"/assessments/{work}")).json()["attempts"] == []

    outsider = await api("stu_good_standing")
    assert (await hand_in(outsider, work, [("a.pdf", PDF)])).status_code == 403
    assert (await hand_in(instructor, work, [("a.pdf", PDF)])).status_code == 403

    now = datetime.now(UTC)
    closed = await assignment(instructor, section, opens_at=(now - timedelta(days=40)).isoformat(),
                              due_at=(now - timedelta(days=30)).isoformat())  # fmt: skip
    assert code(await hand_in(student, closed, [("a.pdf", PDF)])) == (409, "assessment_closed")

    quiz = await instructor.post(
        f"/sections/{section}/assessments",
        json={"type": "quiz", "title": "Check", "max_points": 1,
              "due_at": (now + timedelta(days=2)).isoformat(),
              "questions": [{"type": "true_false", "prompt": "Ready?", "correct_answer": True}]},
    )  # fmt: skip
    assert code(await hand_in(student, quiz.json()["id"], [("a.pdf", PDF)])) == (
        409,
        "invalid_state",
    )
