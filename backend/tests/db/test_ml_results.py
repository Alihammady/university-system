"""ML results (Phase 3 PR 8): status CHECKs, the closed_at rule, uniqueness and access."""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db.base import uuid7
from tests.conftest import assert_violates
from tests.db.test_academics_scheduling import insert_catalog
from tests.db.test_identity import insert_user

PERMISSION_DENIED = "permission denied"
CHECK = "violates check constraint"
UNIQUE = "duplicate key value violates unique constraint"


async def insert_model(connection, version: str = "1.0.0", status: str = "candidate") -> UUID:
    model_id = uuid7()
    await connection.execute(
        text(
            "INSERT INTO ml_models (id, name, version, kind, data_source, status) "
            "VALUES (:id, 'risk_gbm', :version, 'risk', 'synthetic', :status)"
        ),
        {"id": model_id, "version": version, "status": status},
    )
    return model_id


async def insert_prediction(connection, student: UUID, model_id: UUID) -> UUID:
    prediction_id = uuid7()
    await connection.execute(
        text(
            "INSERT INTO risk_predictions (id, student_user_id, model_id, risk_score, risk_level, "
            "top_factors) VALUES (:id, :student, :model, 0.82, 'high', "
            '\'[{"factor": "attendance_last_4_weeks"}]\'::jsonb)'
        ),
        {"id": prediction_id, "student": student, "model": model_id},
    )
    return prediction_id


@pytest.mark.asyncio
async def test_model_registry_rules(migrator_tx) -> None:
    await insert_model(migrator_tx, status="production")
    await assert_violates(
        migrator_tx,
        "INSERT INTO ml_models (id, name, version, kind, data_source) "
        "VALUES (:id, 'risk_gbm', '1.0.0', 'risk', 'synthetic')",
        {"id": uuid7()},
        match=UNIQUE,
    )
    # A second production version of the same model is rejected; retired history is fine.
    with pytest.raises(DBAPIError, match=UNIQUE):
        async with migrator_tx.begin_nested():
            await insert_model(migrator_tx, "2.0.0", status="production")
    await insert_model(migrator_tx, "0.9.0", status="retired")
    insert = (
        "INSERT INTO ml_models (id, name, version, kind, data_source, status, metrics) "
        "VALUES (:id, 'm', :version, :kind, :source, :status, CAST(:metrics AS jsonb))"
    )
    valid = {"kind": "risk", "source": "real", "status": "candidate", "metrics": "{}"}
    for index, change in enumerate(
        (
            {"source": "mixed"},
            {"status": "deployed"},
            {"kind": "chatbot"},
            {"metrics": "[]"},
        )
    ):
        await assert_violates(
            migrator_tx,
            insert,
            {**valid, "id": uuid7(), "version": str(index), **change},
            match=CHECK,
        )


@pytest.mark.asyncio
async def test_risk_prediction_rules(migrator_tx) -> None:
    student = await insert_user(migrator_tx)
    model_id = await insert_model(migrator_tx)
    prediction = await insert_prediction(migrator_tx, student, model_id)
    for assignment in (
        "risk_score = 1.01",
        "risk_score = -0.01",
        "risk_level = 'critical'",
        "top_factors = '{}'::jsonb",
    ):
        await assert_violates(
            migrator_tx,
            f"UPDATE risk_predictions SET {assignment} WHERE id = :id",
            {"id": prediction},
            match=CHECK,
        )
    index = await migrator_tx.scalar(
        text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE indexname = 'ix_risk_predictions_student_user_id_computed_at'"
        )
    )
    assert "(student_user_id, computed_at DESC)" in index


@pytest.mark.asyncio
async def test_risk_alert_closed_at_rule(migrator_tx) -> None:
    student = await insert_user(migrator_tx)
    registrar = await insert_user(migrator_tx, "registrar@example.edu")
    prediction = await insert_prediction(migrator_tx, student, await insert_model(migrator_tx))
    alert_id = uuid7()
    await migrator_tx.execute(
        text(
            "INSERT INTO risk_alerts (id, risk_prediction_id, student_user_id, assigned_to) "
            "VALUES (:id, :prediction, :student, :registrar)"
        ),
        {"id": alert_id, "prediction": prediction, "student": student, "registrar": registrar},
    )
    for assignment in (
        "status = 'closed'",  # closed needs closed_at
        "closed_at = now()",  # an open alert has none
        "status = 'resolved'",
    ):
        await assert_violates(
            migrator_tx,
            f"UPDATE risk_alerts SET {assignment} WHERE id = :id",
            {"id": alert_id},
            match=CHECK,
        )
    await migrator_tx.execute(
        text(
            "UPDATE risk_alerts SET status = 'acknowledged', action_note = 'Met the student' "
            "WHERE id = :id"
        ),
        {"id": alert_id},
    )
    await migrator_tx.execute(
        text("UPDATE risk_alerts SET status = 'closed', closed_at = now() WHERE id = :id"),
        {"id": alert_id},
    )


@pytest.mark.asyncio
async def test_course_recommendation_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    student = await insert_user(migrator_tx)
    model_id = await insert_model(migrator_tx)
    insert = (
        "INSERT INTO course_recommendations (id, student_user_id, semester_id, course_id, score, "
        "reasons, model_id) VALUES (:id, :student, :semester, :course, :score, "
        "CAST(:reasons AS jsonb), :model)"
    )
    valid = {
        "student": student,
        "semester": catalog.semester_id,
        "course": catalog.course_id,
        "score": 0.7,
        "reasons": '["fits your program"]',
        "model": model_id,
    }
    await migrator_tx.execute(text(insert), {"id": uuid7(), **valid})
    await assert_violates(migrator_tx, insert, {"id": uuid7(), **valid}, match=UNIQUE)
    for change in ({"score": 1.5}, {"reasons": "{}"}):
        await assert_violates(
            migrator_tx,
            insert,
            {**valid, "id": uuid7(), "course": catalog.other_course_id, **change},
            match=CHECK,
        )


@pytest.mark.asyncio
async def test_worker_and_readonly_access(role_engines, engine_for) -> None:
    async with role_engines["app_worker"].connect() as connection:
        for table in ("ml_models", "risk_predictions", "risk_alerts", "course_recommendations"):
            for statement in (f"SELECT * FROM {table}", f"DELETE FROM {table}"):
                with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                    await connection.execute(text(statement))
                await connection.rollback()
    async with role_engines["app_api"].connect() as connection:
        for table in ("ml_models", "risk_predictions", "risk_alerts"):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(f"DELETE FROM {table}"))
            await connection.rollback()
    async with engine_for("app_readonly").connect() as connection:
        await connection.execute(text("SELECT name, version, data_source FROM ml_models"))
        await connection.rollback()
        for table in ("risk_predictions", "risk_alerts", "course_recommendations"):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(f"SELECT * FROM {table}"))
            await connection.rollback()
