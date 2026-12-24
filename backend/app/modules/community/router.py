"""Discussion forums and private messaging (ADR-025).

Forums belong to a course offering: its enrolled students and instructors read and post, and
instructors moderate. Messages are private threads between course participants: a student and
the instructors of an offering they take, or any user and staff (admin, registrar, department
head). Students cannot message other students. Row-level security limits threads and messages
to their participants.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.db.base import uuid7
from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.modules.audit.service import record
from app.modules.learning.router import participant
from app.modules.notifications.service import notify
from app.modules.scheduling.router import teaches

router = APIRouter(tags=["community"])
STAFF_ROLES = ("admin", "registrar", "dept_head")
EDIT_WINDOW_MINUTES = 30

# --- Forums -----------------------------------------------------------------------------------


@router.get("/sections/{section_id}/forum")
async def forum(section_id: UUID, session: Session, actor: Actor = require("forum:participate")):
    instructor, _ = await participant(session, actor, section_id)
    rows = await session.execute(
        text(
            "SELECT t.id, t.title, t.pinned, t.locked, t.post_count, t.last_post_at, "
            "t.created_at, t.author_user_id, u.full_name_en AS author_name_en, "
            "u.full_name_ar AS author_name_ar, EXISTS (SELECT 1 FROM section_instructors si "
            "WHERE si.section_id = t.section_id AND si.instructor_user_id = t.author_user_id) "
            "AS by_instructor FROM forum_topics t JOIN users u ON u.id = t.author_user_id "
            "WHERE t.section_id = :s AND t.deleted_at IS NULL "
            "ORDER BY t.pinned DESC, t.last_post_at DESC"
        ),
        {"s": section_id},
    )
    return {"can_moderate": instructor, "items": [dict(r._mapping) for r in rows]}


class TopicBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)


@router.post("/sections/{section_id}/forum", status_code=201)
async def create_topic(
    section_id: UUID,
    body: TopicBody,
    request: Request,
    session: Session,
    actor: Actor = require("forum:participate"),
):
    instructor, _ = await participant(session, actor, section_id)
    topic_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO forum_topics (id, section_id, author_user_id, title, body, created_by) "
            "VALUES (:id, :s, :u, :title, :body, :u)"
        ),
        {
            "id": topic_id,
            "s": section_id,
            "u": actor.user_id,
            "title": body.title,
            "body": body.body,
        },
    )
    if instructor:
        students = await session.execute(
            text(
                "SELECT student_user_id FROM enrollments WHERE section_id = :s "
                "AND status = 'enrolled'"
            ),
            {"s": section_id},
        )
        for student in students.scalars():
            await notify(
                session,
                student,
                "forum.topic",
                {"section_id": str(section_id), "topic_id": str(topic_id), "title": body.title},
            )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="forum.topic_create",
        target_type="forum_topic",
        target_id=topic_id,
        request_id=request_id(request),
    )
    return {"id": topic_id}


async def _topic(session, actor: Actor, topic_id: UUID):
    topic = (
        await session.execute(
            text("SELECT * FROM forum_topics WHERE id = :id AND deleted_at IS NULL"),
            {"id": topic_id},
        )
    ).one_or_none()
    if topic is None:
        raise ApiError(404, "not_found")
    instructor, _ = await participant(session, actor, topic.section_id)
    return topic, instructor


@router.get("/forum-topics/{topic_id}")
async def get_topic(topic_id: UUID, session: Session, actor: Actor = require("forum:participate")):
    topic, instructor = await _topic(session, actor, topic_id)
    author = (
        await session.execute(
            text("SELECT full_name_en, full_name_ar FROM users WHERE id = :id"),
            {"id": topic.author_user_id},
        )
    ).one()
    posts = await session.execute(
        text(
            "SELECT p.id, p.parent_post_id, p.author_user_id, p.created_at, p.edited_at, "
            "(p.deleted_at IS NOT NULL) AS removed, "
            "CASE WHEN p.deleted_at IS NULL THEN p.body END AS body, "
            "u.full_name_en AS author_name_en, u.full_name_ar AS author_name_ar, "
            "EXISTS (SELECT 1 FROM section_instructors si WHERE si.section_id = :s "
            "AND si.instructor_user_id = p.author_user_id) AS by_instructor "
            "FROM forum_posts p JOIN users u ON u.id = p.author_user_id "
            "WHERE p.topic_id = :t ORDER BY p.created_at"
        ),
        {"t": topic_id, "s": topic.section_id},
    )
    data = {k: v for k, v in topic._mapping.items() if k not in ("created_by", "updated_by")}
    data.update(
        author_name_en=author.full_name_en,
        author_name_ar=author.full_name_ar,
        can_moderate=instructor,
        posts=[dict(r._mapping) for r in posts],
    )
    return data


class PostBody(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    parent_post_id: UUID | None = None


@router.post("/forum-topics/{topic_id}/posts", status_code=201)
async def reply(
    topic_id: UUID,
    body: PostBody,
    session: Session,
    actor: Actor = require("forum:participate"),
):
    topic, instructor = await _topic(session, actor, topic_id)
    if topic.locked and not instructor:
        raise ApiError(409, "invalid_state", "This topic is locked.")
    parent_author = None
    if body.parent_post_id:
        parent_author = await session.scalar(
            text(
                "SELECT author_user_id FROM forum_posts WHERE id = :id AND topic_id = :t "
                "AND deleted_at IS NULL"
            ),
            {"id": body.parent_post_id, "t": topic_id},
        )
        if parent_author is None:
            raise ApiError(422, "validation_failed", "Reply to a post in this topic.")
    post_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO forum_posts (id, topic_id, author_user_id, parent_post_id, body, "
            "created_by) VALUES (:id, :t, :u, :parent, :body, :u)"
        ),
        {
            "id": post_id,
            "t": topic_id,
            "u": actor.user_id,
            "parent": body.parent_post_id,
            "body": body.body,
        },
    )
    await session.execute(
        text(
            "UPDATE forum_topics SET post_count = post_count + 1, last_post_at = now() "
            "WHERE id = :id"
        ),
        {"id": topic_id},
    )
    payload = {"section_id": str(topic.section_id), "topic_id": str(topic_id), "title": topic.title}
    for recipient in {topic.author_user_id, parent_author} - {actor.user_id, None}:
        await notify(session, recipient, "forum.reply", payload)
    return {"id": post_id}


class PostEdit(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


@router.patch("/forum-posts/{post_id}")
async def edit_post(
    post_id: UUID, body: PostEdit, session: Session, actor: Actor = require("forum:participate")
):
    """Authors may edit their own post for 30 minutes."""
    post = (
        await session.execute(
            text(
                "SELECT author_user_id, created_at, topic_id FROM forum_posts "
                "WHERE id = :id AND deleted_at IS NULL"
            ),
            {"id": post_id},
        )
    ).one_or_none()
    if post is None:
        raise ApiError(404, "not_found")
    await _topic(session, actor, post.topic_id)
    if post.author_user_id != actor.user_id:
        raise ApiError(403, "forbidden")
    if (datetime.now(UTC) - post.created_at).total_seconds() > EDIT_WINDOW_MINUTES * 60:
        raise ApiError(409, "invalid_state", "Posts can be edited for 30 minutes.")
    await session.execute(
        text(
            "UPDATE forum_posts SET body = :body, edited_at = now(), updated_by = :u WHERE id = :id"
        ),
        {"id": post_id, "body": body.body, "u": actor.user_id},
    )
    return {"id": post_id}


@router.delete("/forum-posts/{post_id}", status_code=204)
async def remove_post(
    post_id: UUID, request: Request, session: Session, actor: Actor = require("forum:participate")
):
    """The author, or an instructor of the offering, removes a post (kept for the audit)."""
    post = (
        await session.execute(
            text(
                "SELECT author_user_id, topic_id FROM forum_posts "
                "WHERE id = :id AND deleted_at IS NULL"
            ),
            {"id": post_id},
        )
    ).one_or_none()
    if post is None:
        raise ApiError(404, "not_found")
    _, instructor = await _topic(session, actor, post.topic_id)
    moderator = instructor and actor.has("forum:moderate_assigned")
    if post.author_user_id != actor.user_id and not moderator:
        raise ApiError(403, "forbidden")
    await session.execute(
        text("UPDATE forum_posts SET deleted_at = now(), updated_by = :u WHERE id = :id"),
        {"id": post_id, "u": actor.user_id},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="forum.post_remove",
        target_type="forum_post",
        target_id=post_id,
        request_id=request_id(request),
    )


class ModerationBody(BaseModel):
    pinned: bool | None = None
    locked: bool | None = None
    removed: bool | None = None


@router.patch("/forum-topics/{topic_id}")
async def moderate_topic(
    topic_id: UUID,
    body: ModerationBody,
    request: Request,
    session: Session,
    actor: Actor = require("forum:participate"),
):
    topic, instructor = await _topic(session, actor, topic_id)
    own = topic.author_user_id == actor.user_id
    moderator = instructor and actor.has("forum:moderate_assigned")
    if (body.pinned is not None or body.locked is not None) and not moderator:
        raise ApiError(403, "forbidden")
    if body.removed and not (moderator or own):
        raise ApiError(403, "forbidden")
    await session.execute(
        text(
            "UPDATE forum_topics SET pinned = COALESCE(:pinned, pinned), "
            "locked = COALESCE(:locked, locked), "
            "deleted_at = CASE WHEN :removed THEN now() ELSE deleted_at END, updated_by = :u "
            "WHERE id = :id"
        ),
        {
            "id": topic_id,
            "pinned": body.pinned,
            "locked": body.locked,
            "removed": bool(body.removed),
            "u": actor.user_id,
        },
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="forum.topic_moderate",
        target_type="forum_topic",
        target_id=topic_id,
        after=body.model_dump(exclude_none=True),
        request_id=request_id(request),
    )
    return {"id": topic_id}


# --- Messaging --------------------------------------------------------------------------------

SHARED_SECTIONS = """
SELECT s.id FROM sections s
WHERE (EXISTS (SELECT 1 FROM enrollments e WHERE e.section_id = s.id AND e.student_user_id = :a
               AND e.status IN ('enrolled', 'completed'))
       AND EXISTS (SELECT 1 FROM section_instructors si WHERE si.section_id = s.id
                   AND si.instructor_user_id = :b))
   OR (EXISTS (SELECT 1 FROM enrollments e WHERE e.section_id = s.id AND e.student_user_id = :b
               AND e.status IN ('enrolled', 'completed'))
       AND EXISTS (SELECT 1 FROM section_instructors si WHERE si.section_id = s.id
                   AND si.instructor_user_id = :a))
   OR (EXISTS (SELECT 1 FROM section_instructors si WHERE si.section_id = s.id
               AND si.instructor_user_id = :a)
       AND EXISTS (SELECT 1 FROM section_instructors si WHERE si.section_id = s.id
                   AND si.instructor_user_id = :b))
"""


async def _is_staff(session, user_id: UUID) -> bool:
    return bool(
        await session.scalar(
            text(
                "SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id "
                "WHERE ur.user_id = :u AND r.code = ANY(:roles) "
                "AND (ur.expires_at IS NULL OR ur.expires_at > now())"
            ),
            {"u": user_id, "roles": list(STAFF_ROLES)},
        )
    )


async def may_message(session, sender: UUID, recipient: UUID, section_id: UUID | None) -> bool:
    if sender == recipient:
        return False
    if await _is_staff(session, sender) or await _is_staff(session, recipient):
        return True
    shared = {
        r
        for r in (
            await session.execute(text(SHARED_SECTIONS), {"a": sender, "b": recipient})
        ).scalars()
    }
    return bool(shared) and (section_id is None or section_id in shared)


@router.get("/me/contacts")
async def contacts(
    session: Session,
    section_id: UUID | None = None,
    q: str | None = None,
    actor: Actor = require("message:send"),
):
    """People the user can start a conversation with: their instructors, the students of
    offerings they teach (filter by ``section_id``), co-instructors and staff."""
    rows = await session.execute(
        text(
            """
            WITH people AS (
                SELECT si.instructor_user_id AS user_id, s.id AS section_id,
                       'instructor' AS relation
                FROM enrollments e JOIN sections s ON s.id = e.section_id
                JOIN semesters t ON t.id = s.semester_id AND t.status IN ('active', 'planned')
                JOIN section_instructors si ON si.section_id = s.id
                WHERE e.student_user_id = :u AND e.status IN ('enrolled', 'completed')
                UNION
                SELECT e.student_user_id, s.id, 'student'
                FROM section_instructors me JOIN sections s ON s.id = me.section_id
                JOIN semesters t ON t.id = s.semester_id AND t.status IN ('active', 'planned')
                JOIN enrollments e ON e.section_id = s.id AND e.status IN ('enrolled', 'completed')
                WHERE me.instructor_user_id = :u
                UNION
                SELECT ur.user_id, NULL::uuid, r.code FROM user_roles ur
                JOIN roles r ON r.id = ur.role_id AND r.code IN ('admin', 'registrar')
            )
            SELECT DISTINCT ON (u.id) u.id, u.full_name_en, u.full_name_ar, u.email,
                   p.relation, p.section_id, c.code AS course_code
            FROM people p JOIN users u ON u.id = p.user_id AND u.status = 'active'
            LEFT JOIN sections s ON s.id = p.section_id
            LEFT JOIN courses c ON c.id = s.course_id
            WHERE u.id <> :u AND (CAST(:s AS uuid) IS NULL OR p.section_id = :s)
              AND (CAST(:q AS text) IS NULL OR u.full_name_en ILIKE '%' || :q || '%'
                   OR u.full_name_ar ILIKE '%' || :q || '%' OR u.email ILIKE '%' || :q || '%')
            ORDER BY u.id, p.relation
            LIMIT 200
            """
        ),
        {"u": actor.user_id, "s": section_id, "q": q or None},
    )
    items = sorted((dict(r._mapping) for r in rows), key=lambda r: r["full_name_en"])
    return {"items": items}


@router.get("/me/threads")
async def my_threads(session: Session, actor: Actor = require("message:send")):
    rows = await session.execute(
        text(
            """
            SELECT t.id, t.subject, t.section_id, t.last_message_at, c.code AS course_code,
                   (SELECT json_agg(json_build_object('id', u.id, 'full_name_en', u.full_name_en,
                           'full_name_ar', u.full_name_ar))
                    FROM thread_participants o JOIN users u ON u.id = o.user_id
                    WHERE o.thread_id = t.id AND o.user_id <> :u) AS others,
                   (SELECT m.body FROM messages m WHERE m.thread_id = t.id
                    ORDER BY m.created_at DESC LIMIT 1) AS last_body,
                   (SELECT count(*) FROM messages m WHERE m.thread_id = t.id
                    AND m.author_user_id <> :u
                    AND (me.last_read_at IS NULL OR m.created_at > me.last_read_at)) AS unread
            FROM thread_participants me
            JOIN message_threads t ON t.id = me.thread_id
            LEFT JOIN sections s ON s.id = t.section_id
            LEFT JOIN courses c ON c.id = s.course_id
            WHERE me.user_id = :u ORDER BY t.last_message_at DESC LIMIT 200
            """
        ),
        {"u": actor.user_id},
    )
    items = [dict(r._mapping) for r in rows]
    return {"unread": sum(i["unread"] for i in items), "items": items}


class ThreadBody(BaseModel):
    recipient_user_id: UUID
    section_id: UUID | None = None
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)


async def _post_message(session, thread_id: UUID, author: UUID, body: str) -> UUID:
    message_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO messages (id, thread_id, author_user_id, body, created_by) "
            "VALUES (:id, :t, :u, :body, :u)"
        ),
        {"id": message_id, "t": thread_id, "u": author, "body": body},
    )
    await session.execute(
        text("UPDATE message_threads SET last_message_at = now() WHERE id = :id"),
        {"id": thread_id},
    )
    await session.execute(
        text(
            "UPDATE thread_participants SET last_read_at = now() "
            "WHERE thread_id = :t AND user_id = :u"
        ),
        {"t": thread_id, "u": author},
    )
    return message_id


@router.post("/threads", status_code=201)
async def start_thread(
    body: ThreadBody,
    request: Request,
    session: Session,
    actor: Actor = require("message:send"),
):
    if not await may_message(session, actor.user_id, body.recipient_user_id, body.section_id):
        raise ApiError(403, "forbidden", "You can message the people in your courses and staff.")
    thread_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO message_threads (id, section_id, subject, created_by) "
            "VALUES (:id, :s, :subject, :u)"
        ),
        {"id": thread_id, "s": body.section_id, "subject": body.subject, "u": actor.user_id},
    )
    for user_id in (actor.user_id, body.recipient_user_id):
        await session.execute(
            text(
                "INSERT INTO thread_participants (id, thread_id, user_id, created_by) "
                "VALUES (:id, :t, :u, :by)"
            ),
            {"id": uuid7(), "t": thread_id, "u": user_id, "by": actor.user_id},
        )
    await _post_message(session, thread_id, actor.user_id, body.body)
    await notify(
        session,
        body.recipient_user_id,
        "message.received",
        {"thread_id": str(thread_id), "subject": body.subject},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="message.thread_start",
        target_type="message_thread",
        target_id=thread_id,
        request_id=request_id(request),
    )
    return {"id": thread_id}


async def _thread(session, actor: Actor, thread_id: UUID):
    # Row-level security returns the thread only to its participants.
    thread = (
        await session.execute(
            text(
                "SELECT t.id, t.subject, t.section_id, c.code AS course_code "
                "FROM message_threads t LEFT JOIN sections s ON s.id = t.section_id "
                "LEFT JOIN courses c ON c.id = s.course_id WHERE t.id = :id"
            ),
            {"id": thread_id},
        )
    ).one_or_none()
    member = await session.scalar(
        text("SELECT 1 FROM thread_participants WHERE thread_id = :t AND user_id = :u"),
        {"t": thread_id, "u": actor.user_id},
    )
    if thread is None or not member:
        raise ApiError(404, "not_found")
    return thread


@router.get("/threads/{thread_id}")
async def get_thread(thread_id: UUID, session: Session, actor: Actor = require("message:send")):
    thread = await _thread(session, actor, thread_id)
    participants = await session.execute(
        text(
            "SELECT u.id, u.full_name_en, u.full_name_ar FROM thread_participants p "
            "JOIN users u ON u.id = p.user_id WHERE p.thread_id = :t"
        ),
        {"t": thread_id},
    )
    messages = await session.execute(
        text(
            "SELECT m.id, m.author_user_id, m.body, m.created_at, u.full_name_en, u.full_name_ar "
            "FROM messages m JOIN users u ON u.id = m.author_user_id WHERE m.thread_id = :t "
            "ORDER BY m.created_at"
        ),
        {"t": thread_id},
    )
    await session.execute(
        text(
            "UPDATE thread_participants SET last_read_at = now() "
            "WHERE thread_id = :t AND user_id = :u"
        ),
        {"t": thread_id, "u": actor.user_id},
    )
    return {
        **thread._mapping,
        "participants": [dict(r._mapping) for r in participants],
        "messages": [dict(r._mapping) for r in messages],
    }


class MessageBody(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


@router.post("/threads/{thread_id}/messages", status_code=201)
async def send_message(
    thread_id: UUID, body: MessageBody, session: Session, actor: Actor = require("message:send")
):
    thread = await _thread(session, actor, thread_id)
    message_id = await _post_message(session, thread_id, actor.user_id, body.body)
    others = await session.execute(
        text("SELECT user_id FROM thread_participants WHERE thread_id = :t AND user_id <> :u"),
        {"t": thread_id, "u": actor.user_id},
    )
    for user_id in others.scalars():
        await notify(
            session,
            user_id,
            "message.received",
            {"thread_id": str(thread_id), "subject": thread.subject},
        )
    return {"id": message_id}


__all__ = ["router", "teaches"]
