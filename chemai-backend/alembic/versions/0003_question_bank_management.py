"""Independent question owners, folder memberships, order and read-only shares.

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.schema import CreateTable, CreateIndex

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def replace_table(name, configure, extra_values=None):
    bind = op.get_bind()
    metadata = sa.MetaData()
    original = sa.Table(name, metadata, autoload_with=bind)
    replacement = original.to_metadata(metadata, name=f"_chemai_0003_{name}")
    configure(replacement)
    bind.execute(CreateTable(replacement))
    values = extra_values or {}
    columns = [column.name for column in replacement.columns]
    expressions = [values[c] if c in values else original.c[c] for c in columns]
    bind.execute(replacement.insert().from_select(columns, sa.select(*expressions)))
    op.drop_table(name)
    op.rename_table(replacement.name, name)
    for index in original.indexes:
        if all(c.name in replacement.c for c in index.columns):
            bind.execute(CreateIndex(index))


def upgrade():
    if op.get_context().as_sql:
        raise RuntimeError("0003 需要在线连接；请停服并备份后迁移")
    def banks(table):
        table.append_column(sa.Column("region", sa.String(100)))
        table.append_column(sa.Column("year", sa.Integer()))
        table.append_column(sa.Column("is_system", sa.Boolean(), nullable=False, server_default="0"))
        table.append_column(sa.Column("order_version", sa.Integer(), nullable=False, server_default="0"))
        table.append_constraint(sa.UniqueConstraint("bank_id", "teacher_id", "school_id", name="uq_exam_banks_owner"))
    replace_table("exam_banks", banks, {"region": sa.null(), "year": sa.null(), "is_system": sa.literal(False), "order_version": sa.literal(0)})
    def questions(table):
        table.c.bank_id.nullable = True
        table.append_column(sa.Column("teacher_id", sa.Integer(), nullable=False))
        table.append_constraint(sa.ForeignKeyConstraint(["teacher_id", "school_id"], ["teachers.teacher_id", "teachers.school_id"],
            name="fk_questions_teacher_id_teachers", ondelete="RESTRICT"))
        table.append_constraint(sa.UniqueConstraint("question_id", "teacher_id", "school_id", name="uq_questions_owner"))
    # Bind the correlated expression to the actual source table used in INSERT SELECT.
    def owner_rebuild():
        bind = op.get_bind()
        m = sa.MetaData()
        source = sa.Table("questions", m, autoload_with=bind)
        b = sa.Table("exam_banks", m, autoload_with=bind)
        target = source.to_metadata(m, name="_chemai_0003_questions")
        questions(target)
        bind.execute(CreateTable(target))
        columns = [c.name for c in source.columns] + ["teacher_id"]
        expressions = list(source.c) + [sa.select(b.c.teacher_id).where(b.c.bank_id == source.c.bank_id).scalar_subquery()]
        bind.execute(target.insert().from_select(columns, sa.select(*expressions)))
        op.drop_table("questions")
        op.rename_table(target.name, "questions")
        for index in source.indexes:
            bind.execute(CreateIndex(index))
        op.create_index("ix_questions_teacher_id", "questions", ["teacher_id"])
    owner_rebuild()
    op.create_table("exam_bank_questions",
        sa.Column("item_id", sa.Integer(), primary_key=True), sa.Column("bank_id", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False), sa.Column("teacher_id", sa.Integer(), nullable=False),
        sa.Column("school_id", sa.Integer(), nullable=False), sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("added_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("bank_id", "question_id", name="uq_exam_bank_questions_member"),
        sa.ForeignKeyConstraint(["bank_id", "teacher_id", "school_id"], ["exam_banks.bank_id", "exam_banks.teacher_id", "exam_banks.school_id"],
            name="fk_exam_bank_questions_bank_id_exam_banks", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id", "teacher_id", "school_id"], ["questions.question_id", "questions.teacher_id", "questions.school_id"],
            name="fk_exam_bank_questions_question_id_questions", ondelete="CASCADE"),
        sa.CheckConstraint("position >= 0", name="ck_exam_bank_questions_member_position"))
    op.create_index("ix_exam_bank_questions_bank_id", "exam_bank_questions", ["bank_id"])
    op.create_index("ix_exam_bank_questions_question_id", "exam_bank_questions", ["question_id"])
    op.execute(sa.text("""INSERT INTO exam_bank_questions
        (bank_id, question_id, teacher_id, school_id, position, added_at)
        SELECT bank_id, question_id, teacher_id, school_id,
        ROW_NUMBER() OVER (PARTITION BY bank_id ORDER BY question_id) - 1, created_at FROM questions"""))
    op.create_table("exam_bank_shares",
        sa.Column("share_id", sa.Integer(), primary_key=True), sa.Column("bank_id", sa.Integer(), nullable=False),
        sa.Column("teacher_id", sa.Integer(), nullable=False), sa.Column("school_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("bank_id", "teacher_id", name="uq_exam_bank_shares_recipient"),
        sa.ForeignKeyConstraint(["bank_id", "school_id"], ["exam_banks.bank_id", "exam_banks.school_id"],
            name="fk_exam_bank_shares_bank_id_exam_banks", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["teacher_id", "school_id"], ["teachers.teacher_id", "teachers.school_id"],
            name="fk_exam_bank_shares_teacher_id_teachers", ondelete="RESTRICT"))
    op.create_index("ix_exam_bank_shares_bank_id", "exam_bank_shares", ["bank_id"])
    op.create_index("ix_exam_bank_shares_teacher_id", "exam_bank_shares", ["teacher_id"])


def downgrade():
    bind = op.get_bind()
    incompatible = bind.execute(sa.text("""SELECT 1 FROM questions q WHERE q.bank_id IS NULL
        OR (SELECT COUNT(*) FROM exam_bank_questions m WHERE m.question_id=q.question_id) != 1
        OR NOT EXISTS (SELECT 1 FROM exam_bank_questions m JOIN exam_banks b ON b.bank_id=m.bank_id
           WHERE m.question_id=q.question_id AND m.bank_id=q.bank_id AND b.teacher_id=q.teacher_id) LIMIT 1""")).first()
    metadata = bind.execute(sa.text("SELECT 1 FROM exam_banks WHERE region IS NOT NULL OR year IS NOT NULL OR is_system != 0 LIMIT 1")).first()
    shares = bind.execute(sa.text("SELECT 1 FROM exam_bank_shares LIMIT 1")).first()
    order = bind.execute(sa.text("""SELECT 1 FROM (SELECT question_id, bank_id,
        LAG(question_id) OVER (PARTITION BY bank_id ORDER BY position,item_id) previous FROM exam_bank_questions)
        WHERE previous > question_id LIMIT 1""")).first()
    if incompatible or metadata or shares or order:
        raise RuntimeError("当前多文件夹、未分类、分享、排序或元数据无法无损降级，请使用升级前备份")
    op.drop_table("exam_bank_shares")
    op.drop_table("exam_bank_questions")
    def questions(table):
        for constraint in list(table.constraints):
            if isinstance(constraint, sa.ForeignKeyConstraint) and any(c.name == "teacher_id" for c in constraint.columns):
                table.constraints.remove(constraint)
            if isinstance(constraint, sa.UniqueConstraint) and constraint.name == "uq_questions_owner":
                table.constraints.remove(constraint)
        table._columns.remove(table.c.teacher_id)
        table.c.bank_id.nullable = False
    replace_table("questions", questions)
    def banks(table):
        for constraint in list(table.constraints):
            if isinstance(constraint, sa.UniqueConstraint) and constraint.name == "uq_exam_banks_owner":
                table.constraints.remove(constraint)
        for name in ("region", "year", "is_system", "order_version"):
            table._columns.remove(table.c[name])
    replace_table("exam_banks", banks)
