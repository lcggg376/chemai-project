"""Give six existing unique constraints distinct names, retaining their columns.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.schema import CreateIndex, CreateTable

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Frozen mappings, independent of future application models.
RENAMES = {
    "students": [("student_id", "school_id"), ("student_id", "class_id")],
    "exam_papers": [("paper_id", "school_id"), ("paper_id", "class_id")],
    "exam_paper_questions": [("paper_id", "question_id"), ("paper_id", "sort_order")],
}


def rebuild(upgrading):
    if op.get_context().as_sql:
        raise RuntimeError("0002 需要在线数据库连接；请先备份并停止应用后执行迁移")
    bind = op.get_bind()
    for name, column_sets in RENAMES.items():
        metadata = sa.MetaData()
        original = sa.Table(name, metadata, autoload_with=bind)
        replacement = original.to_metadata(metadata, name=f"_chemai_0002_{name}")
        for constraint in replacement.constraints:
            if isinstance(constraint, sa.UniqueConstraint):
                columns = tuple(column.name for column in constraint.columns)
                if columns in column_sets:
                    suffix = "_".join(columns) if upgrading else columns[0]
                    constraint.name = f"uq_{name}_{suffix}"
        # CreateTable preserves *both* same-named constraints on downgrade.
        # Alembic batch's name-keyed constraint map would discard one of them.
        bind.execute(CreateTable(replacement))
        names = [column.name for column in original.columns]
        bind.execute(replacement.insert().from_select(names, sa.select(*original.c)))
        op.drop_table(name)
        op.rename_table(replacement.name, name)
        for index in original.indexes:
            bind.execute(CreateIndex(index))


def upgrade():
    rebuild(True)


def downgrade():
    rebuild(False)
