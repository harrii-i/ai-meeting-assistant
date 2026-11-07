"""Alembic: the schema is migration-managed and the models match the migrations exactly.

The session fixture already proves ``upgrade head -> downgrade base -> upgrade head``
runs cleanly on an empty database.
"""

from sqlalchemy import text

from app.core.database import SessionLocal
from tests.integration.conftest import run_alembic


def test_database_is_at_head() -> None:
    heads = run_alembic("heads").stdout.split()[0]
    current = run_alembic("current").stdout.split()[0]
    assert current == heads


def test_models_have_no_unmigrated_changes() -> None:
    # Fails (non-zero exit) if autogenerate would produce any operation.
    assert "No new upgrade operations detected" in run_alembic("check").stdout


async def test_expected_tables_exist() -> None:
    async with SessionLocal() as s:
        tables = set((await s.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))).scalars())
    assert {"alembic_version", "users", "meetings", "refresh_tokens"} <= tables
