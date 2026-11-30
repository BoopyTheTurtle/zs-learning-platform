from logging.config import fileConfig

from alembic import context

from app.config import get_settings
from app.db import SCHEMA, make_engine, metadata, to_sqlalchemy_url

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Tests and tooling may set sqlalchemy.url on the config; otherwise use the service setting.
# Migrations run as the role that owns the schema. CORE_DATABASE_URL never stands in: it is the
# serving role, which owns nothing (SEC-25).
url = config.get_main_option("sqlalchemy.url") or get_settings().migration_database_url
if not url:
    raise RuntimeError(
        "CORE_MIGRATION_DATABASE_URL is not set. Migrations run as core_owner, the role that "
        "owns the core schema; CORE_DATABASE_URL (core_app) serves and cannot migrate."
    )

# The version table lives in the service's own schema, so each service tracks its own history.
OPTIONS = {
    "target_metadata": metadata,
    "version_table_schema": SCHEMA,
    "include_schemas": False,
}


def run_migrations_offline() -> None:
    context.configure(url=to_sqlalchemy_url(url), literal_binds=True, **OPTIONS)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = make_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, **OPTIONS)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
