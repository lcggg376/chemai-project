from logging.config import fileConfig

from alembic import context

from app.database import Base, database_url, make_engine
from app import models  # noqa: F401 -- register model metadata
from app.database import UTCDateTime
from app.json_schemas import SchemaJSON

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def render_item(kind, obj, autogen_context):
    # Revision files freeze storage types, independent of future Python schemas.
    if kind == "type" and isinstance(obj, SchemaJSON):
        return "sa.JSON(none_as_null=True)"
    if kind == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime()"
    return False


if context.is_offline_mode():
    context.configure(url=config.get_main_option("sqlalchemy.url") or database_url(),
                      target_metadata=target_metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"}, render_as_batch=True,
                      render_item=render_item)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(config.get_main_option("sqlalchemy.url") or database_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=True, compare_type=True, render_item=render_item)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
