"""Four-reason diagnosis and recoverable completion jobs; legacy fields stay intact."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = depends_on = None


def timestamps():
    return [sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("updated_at", sa.DateTime(), nullable=False)]


def upgrade():
    op.add_column("students", sa.Column("diagnosis_profile", sa.JSON(none_as_null=True)))
    op.add_column("students", sa.Column("diagnosis_revision", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("students", sa.Column("diagnosis_origin", sa.String(20), nullable=False, server_default="legacy"))
    op.add_column("exam_records", sa.Column("completed_at", sa.DateTime()))
    op.create_table("answer_diagnoses",
        sa.Column("diagnosis_id", sa.Integer(), primary_key=True),
        sa.Column("answer_id", sa.Integer(), sa.ForeignKey("student_answers.answer_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False), sa.Column("result", sa.JSON(none_as_null=True), nullable=False),
        *timestamps(), sa.UniqueConstraint("answer_id"))
    op.create_table("diagnosis_jobs",
        sa.Column("job_id", sa.Integer(), primary_key=True),
        sa.Column("record_id", sa.Integer(), sa.ForeignKey("exam_records.record_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False), sa.Column("state", sa.String(20), nullable=False),
        sa.Column("token", sa.String(64)), sa.Column("lease_until", sa.DateTime()),
        sa.Column("profile_revision", sa.Integer(), nullable=False), sa.Column("processed_count", sa.Integer(), nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False), sa.Column("error_code", sa.String(100)), *timestamps(),
        sa.UniqueConstraint("record_id", "fingerprint", name="uq_diagnosis_jobs_source"),
        sa.CheckConstraint("processed_count >= 0 AND total_count >= 0", name="diagnosis_job_counts"))
    op.create_table("diagnosis_configs",
        sa.Column("config_id", sa.Integer(), primary_key=True),
        sa.Column("teacher_id", sa.Integer(), sa.ForeignKey("teachers.teacher_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("thresholds", sa.JSON(none_as_null=True), nullable=False), *timestamps(), sa.UniqueConstraint("teacher_id"))
    op.create_table("diagnosis_events",
        sa.Column("event_id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("students.student_id", ondelete="RESTRICT")),
        sa.Column("teacher_id", sa.Integer(), sa.ForeignKey("teachers.teacher_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False), sa.Column("detail", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))


def downgrade():
    bind = op.get_bind()
    tables = ("answer_diagnoses", "diagnosis_jobs", "diagnosis_configs", "diagnosis_events")
    if any(bind.execute(sa.text(f'SELECT 1 FROM "{name}" LIMIT 1')).first() for name in tables):
        raise RuntimeError("已有新诊断/任务/配置/审计，不能无损降级；请恢复升级前备份")
    if bind.execute(sa.text("SELECT 1 FROM exam_records WHERE completed_at IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("已有考试完成状态，不能无损降级")
    if bind.execute(sa.text("SELECT 1 FROM students WHERE diagnosis_profile IS NOT NULL OR diagnosis_revision <> 0 LIMIT 1")).first():
        raise RuntimeError("已有四类画像，不能无损降级")
    for name in reversed(tables):
        op.drop_table(name)
    op.drop_column("exam_records", "completed_at")
    for name in ("diagnosis_origin", "diagnosis_revision", "diagnosis_profile"):
        op.drop_column("students", name)
