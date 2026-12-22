"""Alembic environment. Connects with the owning role from WP_MIGRATION_DATABASE_URL."""

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.core.config import get_settings
from app.models import Base

# Any fixed number works. It makes concurrent migration jobs wait for each other.
ADVISORY_LOCK = 7_205_120_001


def run() -> None:
    url = get_settings().migration_database_url
    if url is None:
        raise RuntimeError("Set WP_MIGRATION_DATABASE_URL to run migrations")
    engine = create_engine(url.get_secret_value(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
        with context.begin_transaction():
            connection.execute(text("SET LOCAL lock_timeout = '30s'"))
            connection.execute(text(f"SELECT pg_advisory_xact_lock({ADVISORY_LOCK})"))
            context.run_migrations()


run()
