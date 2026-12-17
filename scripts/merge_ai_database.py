"""Prepare, copy and constrain the Track Children shared PostgreSQL database."""
import argparse
from contextlib import closing
import os
from pathlib import Path
from secrets import randbits
import sys
from tempfile import TemporaryFile
from urllib.parse import unquote, urlsplit

import psycopg2
from psycopg2 import sql

from migrate_system import managed_sql


ROOT = Path(__file__).resolve().parents[1]
AI = ROOT / "ai-service"
BASE = (
    "004_diary_video_insights",
    "005_kdst_assessment",
    "006_progress_reviews",
    "007_child_deletion",
    "007_progress_reviews_all_activities",
)
TABLES = ("diary_video_insights", "progress_reviews")
CLEANUP_TABLES = ("deleted_children", "deleted_child_videos")
COPY_ORDER = {
    **dict.fromkeys(TABLES, ("id",)),
    "deleted_children": ("child_id",),
    "deleted_child_videos": ("child_id", "video_path"),
}
APP_ROLE = "track_children_ai_app"
LEDGER = "ai_vision.schema_migrations"
RELATIONS = AI / "migrations-shared/001_relations.sql"


def connection(variable):
    dsn = os.environ.get(variable)
    if not dsn:
        raise ValueError(f"Set {variable} to the PostgreSQL admin connection string")
    return closing(psycopg2.connect(dsn, connect_timeout=5))


def configure(cur, *, target=False):
    cur.execute("SET LOCAL TIME ZONE 'UTC'; SET LOCAL datestyle TO 'ISO, YMD'")
    if target:
        cur.execute("SET LOCAL lock_timeout = '10s'")
        cur.execute("""
            SELECT pg_advisory_xact_lock(hashtextextended(current_database() || ':system-migrations', 0))
        """)
        cur.execute("""
            SELECT to_regclass('account.users') IS NOT NULL
               AND to_regclass('child.children') IS NOT NULL
               AND to_regclass('diary.diary_entries') IS NOT NULL
        """)
        if not cur.fetchone()[0]:
            raise ValueError("Destination must be a migrated backend database")


def ledger(cur):
    cur.execute("SELECT to_regclass(%s)", (LEDGER,))
    if cur.fetchone()[0] is None:
        return set()
    cur.execute("SELECT version FROM ai_vision.schema_migrations")
    return {version for version, in cur.fetchall()}


def apply(cur, path, version):
    cur.execute(managed_sql(path.read_text(encoding="utf-8-sig")))
    cur.execute("INSERT INTO ai_vision.schema_migrations(version) VALUES (%s)", (version,))


def grant_app_access(cur):
    role = sql.Identifier(APP_ROLE)
    cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
        sql.Identifier(cur.connection.info.dbname), role))
    cur.execute(sql.SQL("GRANT USAGE ON SCHEMA ai_vision TO {}").format(role))
    cur.execute(sql.SQL("""
        GRANT SELECT, INSERT, UPDATE, DELETE
        ON ai_vision.diary_video_insights, ai_vision.progress_reviews TO {}
    """).format(role))
    cur.execute(sql.SQL("""
        GRANT SELECT, INSERT ON ai_vision.deleted_children TO {};
        GRANT SELECT, INSERT, DELETE ON ai_vision.deleted_child_videos TO {}
    """).format(role, role))


def prepare(cur):
    password = os.environ.get("TRACK_SHARED_AI_DB_PASSWORD")
    if not password and (app_url := os.environ.get("TRACK_SHARED_AI_DATABASE_URL")):
        login = urlsplit(app_url)
        if login.username != APP_ROLE or not login.password:
            raise ValueError(f"Shared AI database URL must use {APP_ROLE} with a password")
        password = unquote(login.password)
    if not password:
        raise ValueError("Set TRACK_SHARED_AI_DB_PASSWORD or TRACK_SHARED_AI_DATABASE_URL for the AI login")
    applied = ledger(cur)
    if not applied:
        cur.execute("SELECT to_regnamespace('ai_vision')")
        if cur.fetchone()[0] is not None:
            raise ValueError("Unmanaged ai_vision already exists in destination")
        cur.execute("""
            CREATE SCHEMA ai_vision;
            CREATE TABLE ai_vision.schema_migrations (
                version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now()
            )
        """)
    for version in BASE:
        if version not in applied:
            apply(cur, AI / f"migrations/{version}.sql", version)
    cur.execute("SELECT rolcanlogin AND NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication "
                "OR rolbypassrls) FROM pg_roles WHERE rolname = %s", (APP_ROLE,))
    existing = cur.fetchone()
    role = sql.Identifier(APP_ROLE)
    if existing is None:
        cur.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(role), (password,))
    elif not existing[0]:
        raise ValueError("AI login already exists with incompatible privileges")
    else:
        # An existing role can be shared by multiple databases in this cluster.
        # Leave its password and attributes intact on repeated preparation.
        cur.execute("SELECT 1 FROM pg_auth_members WHERE member = %s::regrole", (APP_ROLE,))
        if cur.fetchone():
            raise ValueError("AI login inherits other database roles")
    grant_app_access(cur)


def columns(cur, table):
    cur.execute("""
        SELECT a.attname, format_type(a.atttypid, a.atttypmod)
        FROM pg_attribute a WHERE a.attrelid = to_regclass(%s)
          AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attname
    """, (f"ai_vision.{table}",))
    return cur.fetchall()


def copy_table(source, target, table):
    fields = columns(source, table)
    if not fields or fields != columns(target, table):
        raise ValueError(f"Incompatible source and destination columns for {table}")
    names = sql.SQL(", ").join(sql.Identifier(name) for name, _ in fields)
    relation = sql.Identifier("ai_vision", table)
    ordering = sql.SQL(", ").join(sql.Identifier(name) for name in COPY_ORDER[table])
    export = sql.SQL("COPY (SELECT {} FROM {} ORDER BY {}) TO STDOUT WITH (FORMAT csv)").format(
        names, relation, ordering)
    load = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT csv)").format(relation, names)
    target.execute(sql.SQL("SELECT count(*) FROM {}").format(relation))
    count = target.fetchone()[0]
    with TemporaryFile() as original, TemporaryFile() as actual:
        source.copy_expert(export, original)
        original.seek(0)
        if not count:
            target.copy_expert(load, original)
            original.seek(0)
        target.copy_expert(export, actual)
        actual.seek(0)
        while True:
            chunk = original.read(1024 * 1024)
            if chunk != actual.read(1024 * 1024):
                raise ValueError(f"Destination differs from source for {table}; transaction rolled back")
            if not chunk:
                break
    target.execute(sql.SQL("SELECT count(*) FROM {}").format(relation))
    print(f"{table}: verified {target.fetchone()[0]} rows")


def transfer(cur):
    applied = ledger(cur)
    if not set(BASE) <= applied or RELATIONS.stem + "_shared" in applied:
        raise ValueError("Copy requires a prepared destination before constraints")
    with connection("TRACK_LEGACY_AI_DSN") as source:
        source.set_session(isolation_level="REPEATABLE READ", readonly=True)
        with source, source.cursor() as origin:
            configure(origin)
            origin.execute("SELECT to_regclass('account.users'), to_regclass(%s)", (LEDGER,))
            if any(origin.fetchone()):
                raise ValueError("Source must be the separate legacy AI database")
            origin.execute("""
                SELECT EXISTS (SELECT FROM public.schema_migrations
                               WHERE version = '008_remove_unused_storage'),
                       EXISTS (SELECT FROM public.schema_migrations
                               WHERE version = '007_child_deletion'),
                       array(SELECT c.relname::text FROM pg_class c
                             JOIN pg_namespace n ON n.oid = c.relnamespace
                             WHERE n.nspname = 'ai_vision' AND c.relkind IN ('r', 'p')
                             ORDER BY c.relname)
            """)
            ready, supports_cleanup, tables = origin.fetchone()
            names = set(tables)
            expected = set(TABLES + CLEANUP_TABLES if supports_cleanup else TABLES)
            if not ready or names != expected:
                raise ValueError("Unexpected legacy AI schema; audit it before copying")
            cur.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
                sql.SQL(", ").join(sql.Identifier("ai_vision", table) for table in COPY_ORDER)))
            # Copy business data before restoring the tombstones that reject new jobs.
            for table in COPY_ORDER:
                if table not in names:
                    cur.execute(sql.SQL("SELECT EXISTS (SELECT FROM {})").format(
                        sql.Identifier("ai_vision", table)))
                    if cur.fetchone()[0]:
                        raise ValueError(f"Legacy source lacks {table} but destination contains rows")
                    continue
                copy_table(origin, cur, table)


def constraints(cur):
    applied = ledger(cur)
    if not set(BASE) <= applied:
        raise ValueError("Run prepare before adding constraints")
    version = RELATIONS.stem + "_shared"
    if version not in applied:
        if not audit(cur):
            raise ValueError("Resolve the reported reference errors before adding constraints")
        apply(cur, RELATIONS, version)


def audit(cur):
    ready = set(BASE) <= ledger(cur)
    if not ready:
        raise ValueError("Run prepare before auditing the shared database")
    clean = True
    for table in TABLES:
        cur.execute(sql.SQL("""
            SELECT count(*) FILTER (WHERE c.id IS NULL),
                   count(*) FILTER (WHERE u.id IS NULL),
                   count(*) FILTER (WHERE c.deleted_at IS NOT NULL)
            FROM {} r LEFT JOIN child.children c ON c.id = r.child_id
                      LEFT JOIN account.users u ON u.id = r.requested_by
        """).format(sql.Identifier("ai_vision", table)))
        missing_children, missing_users, deleted_children = cur.fetchone()
        clean &= not (missing_children or missing_users)
        print(f"{table}: missing children={missing_children}, missing users={missing_users}, "
              f"rows for soft-deleted children={deleted_children}")
    cur.execute("""
        SELECT count(*) FILTER (WHERE i.id IS NULL),
               count(*) FILTER (WHERE i.id IS NOT NULL AND i.child_id <> r.child_id)
        FROM ai_vision.progress_reviews r
        CROSS JOIN LATERAL unnest(r.insight_ids) ref(id)
        LEFT JOIN ai_vision.diary_video_insights i ON i.id = ref.id
    """)
    missing_insights, other_children = cur.fetchone()
    cur.execute("""
        SELECT count(*) FROM ai_vision.progress_reviews r
        WHERE cardinality(r.insight_ids) <>
              (SELECT count(DISTINCT i) FROM unnest(r.insight_ids) i)
    """)
    invalid_sets = cur.fetchone()[0]
    print(f"review links: missing insights={missing_insights}, cross-child insights={other_children}, "
          f"reviews with duplicate or null IDs={invalid_sets}")
    cur.execute("""
        SELECT (SELECT count(*) FROM ai_vision.deleted_children),
               (SELECT count(*) FROM ai_vision.deleted_child_videos),
               (SELECT count(*) FROM ai_vision.deleted_child_videos WHERE btrim(video_path) = ''),
               (SELECT count(*) FROM ai_vision.diary_video_insights i
                JOIN ai_vision.deleted_children d USING (child_id)),
               (SELECT count(*) FROM ai_vision.progress_reviews r
                JOIN ai_vision.deleted_children d USING (child_id))
    """)
    markers, video_paths, blank_paths, stale_insights, stale_reviews = cur.fetchone()
    print(f"legacy cleanup: markers={markers}, paths={video_paths}, blank paths={blank_paths}, "
          f"insights for marked children={stale_insights}, reviews for marked children={stale_reviews}")
    return clean and not (missing_insights or other_children or invalid_sets
                          or blank_paths or stale_insights or stale_reviews)


def preflight(cur, *, require_constraints=False):
    if not audit(cur):
        raise ValueError("Shared AI data audit failed")
    if require_constraints and RELATIONS.stem + "_shared" not in ledger(cur):
        raise ValueError("Shared AI relationship migration has not been applied")
    # Transaction locks are database-scoped, even when two servers use the same database name.
    key = randbits(63)
    cur.execute("SELECT pg_advisory_xact_lock(%s), current_database()", (key,))
    database = cur.fetchone()[1]
    with connection("TRACK_SHARED_AI_DATABASE_URL") as app:
        app.set_session(readonly=True)
        with app, app.cursor() as probe:
            probe.execute("SELECT current_database(), current_user, pg_try_advisory_xact_lock(%s)", (key,))
            app_database, role, locked = probe.fetchone()
            if app_database != database or role != APP_ROLE or locked:
                raise ValueError("AI login must use the restricted role on the audited backend database")
            probe.execute("""
                SELECT EXISTS (
                    SELECT FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE (n.nspname, c.relname) IN (('account', 'users'), ('child', 'children'),
                                                    ('diary', 'diary_entries'))
                      AND has_table_privilege(current_user, c.oid, 'SELECT, INSERT, UPDATE, DELETE')
                )
            """)
            if probe.fetchone()[0]:
                raise ValueError("AI login has direct privileges on private backend tables")
            probe.execute("""
                SELECT (SELECT count(*) FROM ai_vision.diary_video_insights),
                       (SELECT count(*) FROM ai_vision.progress_reviews),
                       (SELECT count(*) FROM ai_vision.deleted_children),
                       (SELECT count(*) FROM ai_vision.deleted_child_videos)
            """)
            print("AI role verified. Readable rows (insights, reviews, deletion markers, video paths):",
                  probe.fetchone())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("prepare", "copy", "audit", "constraints", "preflight"))
    parser.add_argument("--require-constraints", action="store_true", help="Preflight after phase two")
    args = parser.parse_args()
    if args.require_constraints and args.step != "preflight":
        parser.error("--require-constraints is only for preflight")
    try:
        with connection("TRACK_SHARED_ADMIN_DSN") as conn:
            if args.step in ("audit", "preflight"):
                conn.set_session(readonly=True)
            with conn, conn.cursor() as cur:
                configure(cur, target=True)
                if args.step == "audit":
                    return 0 if audit(cur) else 1
                if args.step == "preflight":
                    preflight(cur, require_constraints=args.require_constraints)
                    print("preflight: passed (read-only)")
                    return 0
                {"prepare": prepare, "copy": transfer, "constraints": constraints}[args.step](cur)
    except (ValueError, psycopg2.Error) as error:
        # PostgreSQL details can include row values containing children's data.
        print(getattr(getattr(error, "diag", None), "message_primary", None) or str(error).splitlines()[0],
              file=sys.stderr)
        return 1
    print(f"{args.step}: committed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
