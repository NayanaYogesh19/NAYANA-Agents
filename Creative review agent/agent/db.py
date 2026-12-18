"""Self-hosted PostgreSQL persistence for sessions, reviews, and OAuth users."""
import json
from contextlib import contextmanager

from . import config

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # allows local runs before psycopg is installed
    psycopg = None
    dict_row = None

_initialized_dsn = None

SCHEMA_SQL = """
create table if not exists users (
  email      text primary key,
  name       text not null default '',
  picture    text not null default '',
  last_login timestamptz not null default now()
);

create table if not exists sessions (
  id          text primary key,
  client_slug text not null,
  account_id  text not null,
  user_email  text,
  data        jsonb not null,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index if not exists idx_sessions_client_updated on sessions (client_slug, updated_at desc);

create table if not exists reviews (
  session_id  text not null,
  version     int not null,
  client_slug text not null,
  file_name   text,
  sha256      text,
  verdict     text,
  result      jsonb not null,
  created_at  timestamptz not null default now(),
  primary key (session_id, version)
);
"""


def enabled():
    """True when a PostgreSQL connection string is configured and psycopg is available."""
    return bool(config.DATABASE_URL and psycopg is not None)


def init_db():
    """Create tables idempotently for the configured DATABASE_URL."""
    global _initialized_dsn
    if not enabled():
        return False
    if _initialized_dsn == config.DATABASE_URL:
        return True
    with psycopg.connect(config.DATABASE_URL, autocommit=True) as conn:
        conn.execute(SCHEMA_SQL)
    _initialized_dsn = config.DATABASE_URL
    return True


@contextmanager
def connect():
    """Open a PostgreSQL connection after ensuring the schema exists."""
    init_db()
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row) as conn:
        yield conn


def get_session(session_id):
    with connect() as conn:
        row = conn.execute("select data from sessions where id = %s", (session_id,)).fetchone()
    return row["data"] if row else None


def save_session(session):
    payload = json.dumps(session, ensure_ascii=False)
    with connect() as conn:
        conn.execute(
            """
            insert into sessions (id, client_slug, account_id, user_email, data, updated_at)
            values (%s, %s, %s, %s, %s::jsonb, now())
            on conflict (id) do update
              set client_slug = excluded.client_slug,
                  account_id = excluded.account_id,
                  user_email = coalesce(excluded.user_email, sessions.user_email),
                  data = excluded.data,
                  updated_at = now()
            """,
            (session["id"], session["client"], session.get("account_id", ""), session.get("user_email"), payload),
        )
        conn.commit()


def save_review(session, version):
    result = session["versions"][version - 1]
    payload = json.dumps(result, ensure_ascii=False)
    with connect() as conn:
        conn.execute(
            """
            insert into reviews (session_id, version, client_slug, file_name, sha256, verdict, result)
            values (%s, %s, %s, %s, %s, %s, %s::jsonb)
            on conflict (session_id, version) do update
              set file_name = excluded.file_name,
                  sha256 = excluded.sha256,
                  verdict = excluded.verdict,
                  result = excluded.result
            """,
            (session["id"], version, session["client"], result["file"], result["sha256"],
             result["verdict"]["key"], payload),
        )
        conn.commit()


def history(client_slug, limit=15):
    with connect() as conn:
        rows = conn.execute(
            """
            select id, data->'versions' as versions
            from sessions
            where client_slug = %s and jsonb_array_length(coalesce(data->'versions', '[]'::jsonb)) > 0
            order by updated_at desc
            limit %s
            """,
            (client_slug, limit),
        ).fetchall()
    items = []
    for row in rows:
        versions = row["versions"] or []
        if not versions:
            continue
        last = versions[-1]
        items.append({"id": row["id"], "file": last["file"], "when": last["created"],
                      "verdict": last["verdict"], "versions": len(versions)})
    return items


def upsert_user(email, name="", picture=""):
    if not enabled():
        return
    with connect() as conn:
        conn.execute(
            """
            insert into users (email, name, picture, last_login)
            values (%s, %s, %s, now())
            on conflict (email) do update
              set name = excluded.name,
                  picture = excluded.picture,
                  last_login = now()
            """,
            (email, name, picture),
        )
        conn.commit()


def reset_stale_busy():
    """Clear busy flags left behind if a worker restarted mid-review."""
    if not enabled():
        return 0
    with connect() as conn:
        cur = conn.execute(
            """
            update sessions
            set data = jsonb_set(jsonb_set(jsonb_set(data, '{busy}', 'false'::jsonb), '{step}', '""'::jsonb), '{stage}', '"await_file"'::jsonb),
                updated_at = now()
            where (data->>'busy')::boolean = true
            """
        )
        conn.commit()
        return cur.rowcount
