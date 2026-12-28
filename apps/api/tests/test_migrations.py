import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import create_engine, inspect

ROOT = Path(__file__).resolve().parents[3]
TABLES = {"repositories", "pull_requests", "scans", "scan_files", "findings"}


def run_alembic(env, *args):
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), *args],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_sqlite_migration_round_trip(tmp_path):
    url = f"sqlite+pysqlite:///{(tmp_path / 'vindex-test.db').as_posix()}"
    env = {**os.environ, "DATABASE_URL": url}
    run_alembic(env, "upgrade", "head")
    engine = create_engine(url)
    assert TABLES <= set(inspect(engine).get_table_names())
    run_alembic(env, "check")
    engine.dispose()
    run_alembic(env, "downgrade", "base")
    engine = create_engine(url)
    assert not TABLES.intersection(inspect(engine).get_table_names())
    engine.dispose()


def test_postgresql_offline_ddl():
    # SQL generation only — does not contact a PostgreSQL server.
    env = {**os.environ, "DATABASE_URL": "postgresql+psycopg://test:test@localhost:5434/test"}
    sql = run_alembic(env, "upgrade", "head", "--sql")
    for table in TABLES:
        assert f"CREATE TABLE {table}" in sql
    assert "UUID" in sql
    assert "TIMESTAMP WITH TIME ZONE" in sql
    assert "fk_scan_repo_pr" in sql
