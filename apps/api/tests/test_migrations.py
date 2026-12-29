import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import create_engine, inspect

ROOT = Path(__file__).resolve().parents[3]
TABLES = {"repositories", "pull_requests", "scans", "scan_files", "findings", "scan_features", "review_labels", "scan_context_chunks", "finding_review_events"}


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


def test_incremental_upgrade_preserves_existing_repositories(tmp_path):
    from sqlalchemy import text
    from uuid import uuid4

    url = f"sqlite+pysqlite:///{(tmp_path / 'incremental-vindex.db').as_posix()}"
    env = {**os.environ, "DATABASE_URL": url}
    run_alembic(env, "upgrade", "0001")
    engine = create_engine(url)
    row_id = uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO repositories (id, provider_repo_id, owner, name, full_name, "
            "default_branch, html_url) VALUES (:id, 123, 'example', 'demo', "
            "'example/demo', 'main', 'https://github.com/example/demo')"
        ), {"id": row_id})
    run_alembic(env, "upgrade", "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT provider_repo_id FROM repositories WHERE id = :id"), {"id": row_id}) == 123
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0005"
    engine.dispose()


def test_0002_history_preserved_when_adding_async_fields(tmp_path):
    from sqlalchemy import text
    from uuid import uuid4

    url = f"sqlite+pysqlite:///{(tmp_path / 'async-upgrade.db').as_posix()}"
    env = {**os.environ, "DATABASE_URL": url}
    run_alembic(env, "upgrade", "0002")
    engine = create_engine(url)
    repo, pr, scan = (uuid4().hex for _ in range(3))
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO repositories (id, provider_repo_id, owner, name, full_name, "
            "default_branch, html_url) VALUES (:id, 123, 'example', 'demo', 'example/demo', "
            "'main', 'https://github.com/example/demo')"
        ), {"id": repo})
        connection.execute(text(
            "INSERT INTO pull_requests (id, repo_id, provider_pr_id, number, title, state, draft, "
            "base_ref, head_ref, base_sha, head_sha, created_at, updated_at) VALUES "
            "(:pr, :repo, 456, 1, 'Demo', 'open', false, 'main', 'feature', :base, :head, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ), {"pr": pr, "repo": repo, "base": "a"*40, "head": "b"*40})
        connection.execute(text(
            "INSERT INTO scans (id, repo_id, pr_id, base_sha, head_sha, config_hash, status, progress, "
            "skipped_count) VALUES (:scan, :repo, :pr, :base, :head, :cfg, 'completed', 100, 0)"
        ), {"scan": scan, "repo": repo, "pr": pr, "base": "a"*40, "head": "b"*40, "cfg":"c"*64})
    run_alembic(env, "upgrade", "head")
    with engine.connect() as connection:
        row = connection.execute(text("SELECT status, stage, progress, max_python_files FROM scans WHERE id=:id"),
                                 {"id": scan}).one()
        assert tuple(row) == ("completed", "completed", 100, None)
        assert connection.scalar(text("SELECT count(*) FROM scan_features")) == 0
    engine.dispose()
