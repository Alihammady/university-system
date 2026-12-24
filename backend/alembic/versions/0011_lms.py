"""LMS conversion (ADR-025, ADR-026): learning content and progress, question banks and
advanced quizzes, instructor feedback, discussion forums and private messaging.

Revision ID: 0011_lms
Revises: 0010_password_resets
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.db.triggers import create_updated_at_trigger, drop_updated_at_trigger

revision = "0011_lms"
down_revision = "0010_password_resets"
branch_labels = None
depends_on = None


NEW_TABLES = (
    "question_banks",
    "bank_questions",
    "course_modules",
    "module_items",
    "item_progress",
    "forum_topics",
    "forum_posts",
    "message_threads",
    "thread_participants",
    "messages",
)
# Course structure is not personal data, so reporting may read it.
READONLY_TABLES = ("course_modules", "module_items")
# Progress is a student record: the same visibility as attendance and submissions (0009).
# Message threads are private to their participants; staff roles do not see them.
RLS = {
    "item_progress": "app.can_read_enrollment(enrollment_id)",
    "message_threads": "app.is_thread_participant(id)",
    "thread_participants": "app.is_thread_participant(thread_id)",
    "messages": "app.is_thread_participant(thread_id)",
}
PARTICIPANT_FUNCTION = """
CREATE FUNCTION app.is_thread_participant(thread_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $$
    SELECT app.current_user_id() IS NOT NULL AND EXISTS (
        SELECT 1 FROM public.thread_participants p
        WHERE p.thread_id = is_thread_participant.thread_id
          AND p.user_id = app.current_user_id()
    )
$$
"""
OLD_QUESTION_TYPES = "type IN ('mcq', 'true_false')"
NEW_QUESTION_TYPES = "type IN ('mcq', 'true_false', 'multi_select', 'short_answer', 'numeric')"
OLD_OPTIONS_CHECK = (
    "type <> 'mcq' OR CASE WHEN jsonb_typeof(options) = 'array' "
    "THEN jsonb_array_length(options) >= 2 ELSE false END"
)
NEW_OPTIONS_CHECK = (
    "type NOT IN ('mcq', 'multi_select') OR CASE WHEN jsonb_typeof(options) = 'array' "
    "THEN jsonb_array_length(options) >= 2 ELSE false END"
)


def _upgrade_extras() -> None:
    op.drop_constraint(op.f("ck_quiz_questions_type"), "quiz_questions", type_="check")
    op.create_check_constraint(op.f("ck_quiz_questions_type"), "quiz_questions", NEW_QUESTION_TYPES)
    op.drop_constraint(op.f("ck_quiz_questions_mcq_has_options"), "quiz_questions", type_="check")
    op.create_check_constraint(
        op.f("ck_quiz_questions_mcq_has_options"), "quiz_questions", NEW_OPTIONS_CHECK
    )
    op.create_check_constraint(
        op.f("ck_assessments_draw_count_positive"),
        "assessments",
        "draw_count IS NULL OR draw_count >= 1",
    )
    op.create_check_constraint(
        op.f("ck_submissions_manual_score_not_negative"),
        "submissions",
        "manual_score IS NULL OR manual_score >= 0",
    )
    for table in NEW_TABLES:
        op.execute(create_updated_at_trigger(table))
    # No DELETE: content and posts are soft-deleted, progress is un-completed, history is kept.
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON {', '.join(NEW_TABLES)} TO app_api")
    op.execute(f"GRANT SELECT ON {', '.join(READONLY_TABLES)} TO app_readonly")
    op.execute(PARTICIPANT_FUNCTION)
    op.execute("REVOKE EXECUTE ON FUNCTION app.is_thread_participant(uuid) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app.is_thread_participant(uuid) TO app_api")
    for table, visible in RLS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_migrator_all ON {table} TO app_migrator "
            "USING (true) WITH CHECK (true)"
        )
        op.execute(
            f"CREATE POLICY {table}_api_select ON {table} FOR SELECT TO app_api USING ({visible})"
        )
        op.execute(
            f"CREATE POLICY {table}_api_update ON {table} FOR UPDATE TO app_api "
            f"USING ({visible}) WITH CHECK (true)"
        )
        op.execute(
            f"CREATE POLICY {table}_api_insert ON {table} FOR INSERT TO app_api WITH CHECK (true)"
        )


def _downgrade_extras() -> None:
    for table in reversed(tuple(RLS)):
        for suffix in ("api_insert", "api_update", "api_select", "migrator_all"):
            op.execute(f"DROP POLICY IF EXISTS {table}_{suffix} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS app.is_thread_participant(uuid)")
    for table in NEW_TABLES:
        op.execute(drop_updated_at_trigger(table))
    op.drop_constraint(
        op.f("ck_submissions_manual_score_not_negative"), "submissions", type_="check"
    )
    op.drop_constraint(op.f("ck_assessments_draw_count_positive"), "assessments", type_="check")
    # The earlier schema cannot hold the new question types: downgrading removes them.
    op.execute("DELETE FROM quiz_questions WHERE type NOT IN ('mcq', 'true_false')")
    op.drop_constraint(op.f("ck_quiz_questions_mcq_has_options"), "quiz_questions", type_="check")
    op.create_check_constraint(
        op.f("ck_quiz_questions_mcq_has_options"), "quiz_questions", OLD_OPTIONS_CHECK
    )
    op.drop_constraint(op.f("ck_quiz_questions_type"), "quiz_questions", type_="check")
    op.create_check_constraint(op.f("ck_quiz_questions_type"), "quiz_questions", OLD_QUESTION_TYPES)


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "question_banks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("length(title) > 0", name=op.f("ck_question_banks_title_not_blank")),
        sa.ForeignKeyConstraint(
            ["course_id"], ["courses.id"], name=op.f("fk_question_banks_course_id_courses")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_question_banks_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.id"], name=op.f("fk_question_banks_owner_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_question_banks_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_question_banks")),
    )
    op.create_index(
        op.f("ix_question_banks_course_id"), "question_banks", ["course_id"], unique=False
    )
    op.create_index(
        op.f("ix_question_banks_owner_user_id"), "question_banks", ["owner_user_id"], unique=False
    )
    op.create_table(
        "bank_questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("bank_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "correct_answer",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="Never sent to students (T-I2).",
        ),
        sa.Column("points", sa.Numeric(precision=7, scale=2), server_default="1", nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("difficulty", sa.Text(), server_default="medium", nullable=False),
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "difficulty IN ('easy', 'medium', 'hard')", name=op.f("ck_bank_questions_difficulty")
        ),
        sa.CheckConstraint(
            "type IN ('mcq', 'true_false', 'multi_select', 'short_answer', 'numeric')",
            name=op.f("ck_bank_questions_type"),
        ),
        sa.CheckConstraint(
            "type NOT IN ('mcq', 'multi_select') OR CASE WHEN jsonb_typeof(options) = 'array' THEN jsonb_array_length(options) >= 2 ELSE false END",
            name=op.f("ck_bank_questions_choice_has_options"),
        ),
        sa.CheckConstraint("length(prompt) > 0", name=op.f("ck_bank_questions_prompt_not_blank")),
        sa.CheckConstraint("points > 0", name=op.f("ck_bank_questions_points_positive")),
        sa.ForeignKeyConstraint(
            ["bank_id"],
            ["question_banks.id"],
            name=op.f("fk_bank_questions_bank_id_question_banks"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_bank_questions_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_bank_questions_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bank_questions")),
    )
    op.create_index(op.f("ix_bank_questions_bank_id"), "bank_questions", ["bank_id"], unique=False)
    op.create_table(
        "course_modules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("section_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column("unlock_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "status IN ('draft', 'published')", name=op.f("ck_course_modules_status")
        ),
        sa.CheckConstraint("length(title) > 0", name=op.f("ck_course_modules_title_not_blank")),
        sa.CheckConstraint("position >= 1", name=op.f("ck_course_modules_position_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_course_modules_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["sections.id"], name=op.f("fk_course_modules_section_id_sections")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_course_modules_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_course_modules")),
    )
    op.create_index(
        op.f("ix_course_modules_section_id_position"),
        "course_modules",
        ["section_id", "position"],
        unique=False,
    )
    op.create_table(
        "forum_topics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("section_id", sa.Uuid(), nullable=False),
        sa.Column("author_user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("pinned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("locked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("post_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "last_post_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("length(body) > 0", name=op.f("ck_forum_topics_body_not_blank")),
        sa.CheckConstraint("length(title) > 0", name=op.f("ck_forum_topics_title_not_blank")),
        sa.CheckConstraint("post_count >= 0", name=op.f("ck_forum_topics_post_count_not_negative")),
        sa.ForeignKeyConstraint(
            ["author_user_id"], ["users.id"], name=op.f("fk_forum_topics_author_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_forum_topics_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["sections.id"], name=op.f("fk_forum_topics_section_id_sections")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_forum_topics_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forum_topics")),
    )
    op.create_index(
        op.f("ix_forum_topics_author_user_id"), "forum_topics", ["author_user_id"], unique=False
    )
    op.create_index(
        op.f("ix_forum_topics_section_id_last_post_at"),
        "forum_topics",
        ["section_id", "last_post_at"],
        unique=False,
    )
    op.create_table(
        "message_threads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("section_id", sa.Uuid(), nullable=True),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column(
            "last_message_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "length(subject) > 0", name=op.f("ck_message_threads_subject_not_blank")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_message_threads_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["sections.id"], name=op.f("fk_message_threads_section_id_sections")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_message_threads_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_threads")),
    )
    op.create_index(
        op.f("ix_message_threads_section_id"), "message_threads", ["section_id"], unique=False
    )
    op.create_table(
        "forum_posts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Uuid(), nullable=False),
        sa.Column("author_user_id", sa.Uuid(), nullable=False),
        sa.Column("parent_post_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("length(body) > 0", name=op.f("ck_forum_posts_body_not_blank")),
        sa.ForeignKeyConstraint(
            ["author_user_id"], ["users.id"], name=op.f("fk_forum_posts_author_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_forum_posts_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["parent_post_id"],
            ["forum_posts.id"],
            name=op.f("fk_forum_posts_parent_post_id_forum_posts"),
        ),
        sa.ForeignKeyConstraint(
            ["topic_id"], ["forum_topics.id"], name=op.f("fk_forum_posts_topic_id_forum_topics")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_forum_posts_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forum_posts")),
    )
    op.create_index(
        op.f("ix_forum_posts_author_user_id"), "forum_posts", ["author_user_id"], unique=False
    )
    op.create_index(
        op.f("ix_forum_posts_parent_post_id"), "forum_posts", ["parent_post_id"], unique=False
    )
    op.create_index(
        op.f("ix_forum_posts_topic_id_created_at"),
        "forum_posts",
        ["topic_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("author_user_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("length(body) > 0", name=op.f("ck_messages_body_not_blank")),
        sa.ForeignKeyConstraint(
            ["author_user_id"], ["users.id"], name=op.f("fk_messages_author_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_messages_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["message_threads.id"],
            name=op.f("fk_messages_thread_id_message_threads"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_messages_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
    )
    op.create_index(
        op.f("ix_messages_author_user_id"), "messages", ["author_user_id"], unique=False
    )
    op.create_index(
        op.f("ix_messages_thread_id_created_at"),
        "messages",
        ["thread_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "module_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("material_id", sa.Uuid(), nullable=True),
        sa.Column("assessment_id", sa.Uuid(), nullable=True),
        sa.Column("required", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "kind <> 'assessment' OR assessment_id IS NOT NULL",
            name=op.f("ck_module_items_assessment_required"),
        ),
        sa.CheckConstraint(
            "kind <> 'material' OR material_id IS NOT NULL",
            name=op.f("ck_module_items_material_required"),
        ),
        sa.CheckConstraint(
            "kind <> 'page' OR body IS NOT NULL", name=op.f("ck_module_items_body_required")
        ),
        sa.CheckConstraint(
            "kind IN ('page', 'link', 'video', 'material', 'assessment')",
            name=op.f("ck_module_items_kind"),
        ),
        sa.CheckConstraint(
            "kind NOT IN ('link', 'video') OR url IS NOT NULL",
            name=op.f("ck_module_items_url_required"),
        ),
        sa.CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0",
            name=op.f("ck_module_items_minutes_positive"),
        ),
        sa.CheckConstraint("length(title) > 0", name=op.f("ck_module_items_title_not_blank")),
        sa.CheckConstraint("position >= 1", name=op.f("ck_module_items_position_positive")),
        sa.ForeignKeyConstraint(
            ["assessment_id"],
            ["assessments.id"],
            name=op.f("fk_module_items_assessment_id_assessments"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_module_items_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["material_id"],
            ["course_materials.id"],
            name=op.f("fk_module_items_material_id_course_materials"),
        ),
        sa.ForeignKeyConstraint(
            ["module_id"],
            ["course_modules.id"],
            name=op.f("fk_module_items_module_id_course_modules"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_module_items_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_module_items")),
    )
    op.create_index(
        op.f("ix_module_items_assessment_id"), "module_items", ["assessment_id"], unique=False
    )
    op.create_index(
        op.f("ix_module_items_material_id"), "module_items", ["material_id"], unique=False
    )
    op.create_index(
        op.f("ix_module_items_module_id_position"),
        "module_items",
        ["module_id", "position"],
        unique=False,
    )
    op.create_table(
        "thread_participants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_thread_participants_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["message_threads.id"],
            name=op.f("fk_thread_participants_thread_id_message_threads"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_thread_participants_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_thread_participants_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_thread_participants")),
        sa.UniqueConstraint(
            "thread_id", "user_id", name=op.f("uq_thread_participants_thread_id_user_id")
        ),
    )
    op.create_index(
        op.f("ix_thread_participants_user_id"), "thread_participants", ["user_id"], unique=False
    )
    op.create_table(
        "item_progress",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("enrollment_id", sa.Uuid(), nullable=False),
        sa.Column("first_viewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_viewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_item_progress_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["enrollment_id"],
            ["enrollments.id"],
            name=op.f("fk_item_progress_enrollment_id_enrollments"),
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["module_items.id"], name=op.f("fk_item_progress_item_id_module_items")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_item_progress_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_progress")),
        sa.UniqueConstraint(
            "item_id", "enrollment_id", name=op.f("uq_item_progress_item_id_enrollment_id")
        ),
    )
    op.create_index(
        op.f("ix_item_progress_enrollment_id"), "item_progress", ["enrollment_id"], unique=False
    )
    op.add_column("assessments", sa.Column("draw_count", sa.Integer(), nullable=True))
    op.add_column("quiz_questions", sa.Column("explanation", sa.Text(), nullable=True))
    op.add_column("quiz_questions", sa.Column("bank_question_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_quiz_questions_bank_question_id"),
        "quiz_questions",
        ["bank_question_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_quiz_questions_bank_question_id_bank_questions"),
        "quiz_questions",
        "bank_questions",
        ["bank_question_id"],
        ["id"],
    )
    op.add_column(
        "submissions",
        sa.Column("question_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "submissions", sa.Column("manual_score", sa.Numeric(precision=7, scale=2), nullable=True)
    )
    op.add_column("submissions", sa.Column("feedback", sa.Text(), nullable=True))
    op.add_column("submissions", sa.Column("graded_by", sa.Uuid(), nullable=True))
    op.add_column("submissions", sa.Column("graded_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_submissions_graded_by"), "submissions", ["graded_by"], unique=False)
    op.create_foreign_key(
        op.f("fk_submissions_graded_by_users"), "submissions", "users", ["graded_by"], ["id"]
    )
    # ### end Alembic commands ###
    _upgrade_extras()


def downgrade() -> None:
    _downgrade_extras()
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_constraint(op.f("fk_submissions_graded_by_users"), "submissions", type_="foreignkey")
    op.drop_index(op.f("ix_submissions_graded_by"), table_name="submissions")
    op.drop_column("submissions", "graded_at")
    op.drop_column("submissions", "graded_by")
    op.drop_column("submissions", "feedback")
    op.drop_column("submissions", "manual_score")
    op.drop_column("submissions", "question_ids")
    op.drop_constraint(
        op.f("fk_quiz_questions_bank_question_id_bank_questions"),
        "quiz_questions",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_quiz_questions_bank_question_id"), table_name="quiz_questions")
    op.drop_column("quiz_questions", "bank_question_id")
    op.drop_column("quiz_questions", "explanation")
    op.drop_column("assessments", "draw_count")
    op.drop_index(op.f("ix_item_progress_enrollment_id"), table_name="item_progress")
    op.drop_table("item_progress")
    op.drop_index(op.f("ix_thread_participants_user_id"), table_name="thread_participants")
    op.drop_table("thread_participants")
    op.drop_index(op.f("ix_module_items_module_id_position"), table_name="module_items")
    op.drop_index(op.f("ix_module_items_material_id"), table_name="module_items")
    op.drop_index(op.f("ix_module_items_assessment_id"), table_name="module_items")
    op.drop_table("module_items")
    op.drop_index(op.f("ix_messages_thread_id_created_at"), table_name="messages")
    op.drop_index(op.f("ix_messages_author_user_id"), table_name="messages")
    op.drop_table("messages")
    op.drop_index(op.f("ix_forum_posts_topic_id_created_at"), table_name="forum_posts")
    op.drop_index(op.f("ix_forum_posts_parent_post_id"), table_name="forum_posts")
    op.drop_index(op.f("ix_forum_posts_author_user_id"), table_name="forum_posts")
    op.drop_table("forum_posts")
    op.drop_index(op.f("ix_message_threads_section_id"), table_name="message_threads")
    op.drop_table("message_threads")
    op.drop_index(op.f("ix_forum_topics_section_id_last_post_at"), table_name="forum_topics")
    op.drop_index(op.f("ix_forum_topics_author_user_id"), table_name="forum_topics")
    op.drop_table("forum_topics")
    op.drop_index(op.f("ix_course_modules_section_id_position"), table_name="course_modules")
    op.drop_table("course_modules")
    op.drop_index(op.f("ix_bank_questions_bank_id"), table_name="bank_questions")
    op.drop_table("bank_questions")
    op.drop_index(op.f("ix_question_banks_owner_user_id"), table_name="question_banks")
    op.drop_index(op.f("ix_question_banks_course_id"), table_name="question_banks")
    op.drop_table("question_banks")
    # ### end Alembic commands ###
