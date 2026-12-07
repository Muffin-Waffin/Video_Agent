from __future__ import annotations

import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

SESSION_TTL_DAYS = int(os.getenv("SESSION_TTL_DAYS", "30"))

_ENGINE: Engine | None = None

metadata = MetaData()

users_table = Table(
    "users",
    metadata,
    Column("id", String, primary_key=True),
    Column("email", String, unique=True, nullable=False),
    Column("name", String, nullable=True),
    Column("picture", String, nullable=True),
    Column("created_at", String, nullable=False),
)

sessions_table = Table(
    "sessions",
    metadata,
    Column("token", String, primary_key=True),
    Column("user_id", String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("expires_at", String, nullable=False),
    Column("created_at", String, nullable=False),
)

runs_table = Table(
    "runs",
    metadata,
    Column("thread_id", String, primary_key=True),
    Column("user_id", String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("topic", Text, nullable=False),
    Column("status", String, nullable=False),
    Column("story_id", String, nullable=True),
    Column("run_dir", Text, nullable=True),
    Column("interrupt_json", Text, nullable=True),
    Column("result_json", Text, nullable=True),
    Column("error", Text, nullable=True),
    Column("created_at", String, nullable=False),
    Column("updated_at", String, nullable=False),
)

Index("idx_runs_user_id", runs_table.c.user_id, runs_table.c.created_at)
Index("idx_runs_story_id", runs_table.c.user_id, runs_table.c.story_id)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_database_url() -> str:
    raw = (os.getenv("DATABASE_URL") or "").strip()
    if raw:
        if raw.startswith("postgres://"):
            return "postgresql+psycopg://" + raw[len("postgres://") :]
        if raw.startswith("postgresql://"):
            return "postgresql+psycopg://" + raw[len("postgresql://") :]
        return raw

    db_path = Path(os.getenv("BACKEND_DB_PATH") or Path(__file__).parent / "app.db")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{db_path}"


def _get_engine() -> Engine:
    global _ENGINE
    if _ENGINE is None:
        url = _resolve_database_url()
        if url.startswith("sqlite:"):
            _ENGINE = create_engine(url, connect_args={"check_same_thread": False})
        else:
            _ENGINE = create_engine(url, pool_pre_ping=True)
    return _ENGINE


def init_db() -> None:
    """Create database tables if they do not exist."""
    engine = _get_engine()
    metadata.create_all(engine)


def upsert_google_user(
    google_sub: str,
    email: str,
    name: str | None = None,
    picture: str | None = None,
) -> dict[str, Any]:
    """Create or update a Google-authenticated user and return their public record."""
    now = _now_iso()
    engine = _get_engine()
    values = {
        "id": google_sub,
        "email": email,
        "name": name,
        "picture": picture,
        "created_at": now,
    }
    if engine.dialect.name == "postgresql":
        stmt = pg_insert(users_table).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=[users_table.c.id],
            set_={
                "email": stmt.excluded.email,
                "name": stmt.excluded.name if name is not None else users_table.c.name,
                "picture": stmt.excluded.picture if picture is not None else users_table.c.picture,
            },
        )
    else:
        stmt = sqlite_insert(users_table).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=[users_table.c.id],
            set_={
                "email": stmt.excluded.email,
                "name": stmt.excluded.name if name is not None else users_table.c.name,
                "picture": stmt.excluded.picture if picture is not None else users_table.c.picture,
            },
        )

    with engine.begin() as conn:
        conn.execute(stmt)
        row = conn.execute(
            select(
                users_table.c.id,
                users_table.c.email,
                users_table.c.name,
                users_table.c.picture,
                users_table.c.created_at,
            ).where(users_table.c.id == google_sub)
        ).mappings().first()
    return dict(row)  # type: ignore[arg-type]


def create_session(user_id: str) -> str:
    """Issue a new bearer session token for user_id."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(days=SESSION_TTL_DAYS)).isoformat()
    with _get_engine().begin() as conn:
        conn.execute(
            sessions_table.insert().values(
                token=token,
                user_id=user_id,
                expires_at=expires_at,
                created_at=now.isoformat(),
            )
        )
    return token


def get_user_by_token(token: str) -> dict[str, Any] | None:
    """Return user dict for a valid, non-expired bearer token."""
    with _get_engine().connect() as conn:
        row = conn.execute(
            select(
                users_table.c.id,
                users_table.c.email,
                users_table.c.name,
                users_table.c.picture,
                users_table.c.created_at,
                sessions_table.c.expires_at,
            )
            .select_from(sessions_table.join(users_table, users_table.c.id == sessions_table.c.user_id))
            .where(sessions_table.c.token == token)
        ).mappings().first()
    if not row:
        return None
    if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
        delete_session(token)
        return None
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "picture": row["picture"],
        "created_at": row["created_at"],
    }


def delete_session(token: str) -> None:
    with _get_engine().begin() as conn:
        conn.execute(delete(sessions_table).where(sessions_table.c.token == token))


def create_run(thread_id: str, user_id: str, topic: str) -> dict[str, Any]:
    now = _now_iso()
    with _get_engine().begin() as conn:
        conn.execute(
            runs_table.insert().values(
                thread_id=thread_id,
                user_id=user_id,
                topic=topic,
                status="running",
                story_id=None,
                run_dir=None,
                interrupt_json=None,
                result_json="{}",
                error=None,
                created_at=now,
                updated_at=now,
            )
        )
    return get_run(thread_id, user_id)  # type: ignore[return-value]


def update_run(
    thread_id: str,
    *,
    status: str | None = None,
    story_id: str | None = None,
    run_dir: str | None = None,
    interrupt_info: dict[str, Any] | None = ...,  # type: ignore[assignment]
    result: dict[str, Any] | None = None,
    error: str | None = ...,  # type: ignore[assignment]
) -> None:
    values: dict[str, Any] = {"updated_at": _now_iso()}
    if status is not None:
        values["status"] = status
    if story_id is not None:
        values["story_id"] = story_id
    if run_dir is not None:
        values["run_dir"] = run_dir
    if interrupt_info is not ...:
        values["interrupt_json"] = json.dumps(interrupt_info) if interrupt_info is not None else None
    if result is not None:
        values["result_json"] = json.dumps(result)
    if error is not ...:
        values["error"] = error

    with _get_engine().begin() as conn:
        conn.execute(
            update(runs_table).where(runs_table.c.thread_id == thread_id).values(**values)
        )


def _row_to_run(row: Any) -> dict[str, Any]:
    return {
        "thread_id": row["thread_id"],
        "user_id": row["user_id"],
        "topic": row["topic"],
        "status": row["status"],
        "story_id": row["story_id"],
        "run_dir": row["run_dir"],
        "interrupt": json.loads(row["interrupt_json"]) if row["interrupt_json"] else None,
        "result": json.loads(row["result_json"]) if row["result_json"] else {},
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_run(thread_id: str, user_id: str) -> dict[str, Any] | None:
    with _get_engine().connect() as conn:
        row = conn.execute(
            select(runs_table).where(
                runs_table.c.thread_id == thread_id,
                runs_table.c.user_id == user_id,
            )
        ).mappings().first()
    return _row_to_run(row) if row else None


def list_runs(user_id: str) -> list[dict[str, Any]]:
    with _get_engine().connect() as conn:
        rows = conn.execute(
            select(runs_table)
            .where(runs_table.c.user_id == user_id)
            .order_by(runs_table.c.created_at.desc())
        ).mappings().all()
    return [_row_to_run(r) for r in rows]


def delete_run(thread_id: str, user_id: str) -> bool:
    with _get_engine().begin() as conn:
        cur = conn.execute(
            delete(runs_table).where(
                runs_table.c.thread_id == thread_id,
                runs_table.c.user_id == user_id,
            )
        )
        return cur.rowcount > 0


def rename_run(thread_id: str, user_id: str, topic: str) -> bool:
    with _get_engine().begin() as conn:
        cur = conn.execute(
            update(runs_table)
            .where(
                runs_table.c.thread_id == thread_id,
                runs_table.c.user_id == user_id,
            )
            .values(topic=topic, updated_at=_now_iso())
        )
        return cur.rowcount > 0


def user_owns_story(user_id: str, story_id: str) -> bool:
    with _get_engine().connect() as conn:
        row = conn.execute(
            select(runs_table.c.thread_id)
            .where(
                runs_table.c.user_id == user_id,
                runs_table.c.story_id == story_id,
            )
            .limit(1)
        ).first()
    return row is not None
