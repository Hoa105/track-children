"""Run shared PostgreSQL regression tests in a new disposable Docker instance."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen
from uuid import uuid4
from xml.etree.ElementTree import ParseError

from migrate_system import Database, build_batch
from test_auth_high_risk import backend_counts, flutter_counts


ROOT = Path(__file__).resolve().parents[1]
PG_IMAGE = "pgvector/pgvector:pg16"
DB_USER = "track_children"
# prepare_auth_v2_test_db.test_url() selects this database on the configured host.
AUTH_V2_TEST_DATABASE = "auth_v2_20261118_test"
BACKEND_DATABASES = {
    "DATABASE_URL": "application_test",
    "AUTH_TEST_DATABASE_URL": "auth_test",
    "AUTH_MIGRATION_TEST_DATABASE_URL": "auth_migrations_test",
    "GROWTH_TEST_DATABASE_URL": "regression_growth_test",
    "SHARING_TEST_DATABASE_URL": "regression_sharing_test",
    "TEETHING_TEST_DATABASE_URL": "regression_teething_test",
    "ASSESSMENT_TEST_DATABASE_URL": "assessment_admin_test_regression",
}


def docker(*args, **options):
    return subprocess.run(["docker", *args], check=True, **options)


def host_port(name, port):
    binding = docker("port", name, f"{port}/tcp", capture_output=True, text=True).stdout.strip()
    host, published = binding.split(":")
    if host != "127.0.0.1" or not published.isdigit():
        raise RuntimeError("Test service must have an isolated loopback port")
    return published


def wait_for(check):
    for _ in range(60):
        if check():
            return
        time.sleep(1)
    raise RuntimeError("Disposable test service did not become ready")


def minio_ready(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/minio/health/live", timeout=1) as response:
            return response.status == 200
    except OSError:
        return False


def test_environment():
    keep = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "WINDIR", "USERPROFILE",
            "HOME", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
            "PROGRAMFILES(X86)", "PROGRAMW6432",
            "TEMP", "TMP", "LANG", "FLUTTER_ROOT", "PUB_CACHE", "NUMBER_OF_PROCESSORS",
            "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"}
    env = {key: value for key, value in os.environ.items() if key.upper() in keep}
    return {**env, "APP_ENV": "local", "AUTH_SIMULATION": "false", "AUTH_V2_ENABLED": "false",
            "AUTH_025_TEST_APPROVED": "true", "AUTH_026_TEST_APPROVED": "true",
            "AUTH_SECRET": token_urlsafe(40), "AI_SERVICE_TOKEN": "",
            "PYTHONPATH": os.pathsep.join((str(ROOT / "backend"), str(ROOT))),
            "AI_SERVICE_URL": "http://127.0.0.1:1", "TRACK_REQUIRE_SHARED_AI_TEST": "true"}


def run_step(name, command, cwd, env, report, results, counts=None):
    print(f"Running {name}", flush=True)
    log = report / f"{name}.log"
    # Windows exposes npm and Flutter as command scripts.
    shell = os.name == "nt" and Path(command[0]).suffix.lower() in {".bat", ".cmd"}
    with log.open("wb") as output:
        code = subprocess.run(command, cwd=cwd, env=env, stdout=output,
                              stderr=subprocess.STDOUT, shell=shell, timeout=900).returncode
    result = {"exit_code": code}
    if counts:
        try:
            result.update(counts())
        except (OSError, ValueError, ParseError):
            result["report_missing"] = True
    result["passed"] = (code == 0 and not result.get("failed") and not result.get("skipped")
                        and not result.get("report_missing") and result.get("complete", True)
                        and result.get("total", 1) > 0)
    results[name] = result
    print(name, result, flush=True)


def pytest_command(paths, report, name):
    return [sys.executable, "-m", "pytest", *paths, "-q", "--tb=short", "-p", "no:cacheprovider",
            "--basetemp", str(report / f"{name}-tmp"), "--junitxml", str(report / f"{name}.xml")]


def prepare_backend(container, env, report, results, base_url):
    template = "shared_template_test"
    docker("exec", container, "createdb", "-U", DB_USER, template)
    spec = Database("backend", container, template, ROOT / "backend/migrations", "account.users")
    with (report / "backend-bootstrap.log").open("wb") as output:
        docker("exec", "-i", container, "psql", "-Xq", "-U", DB_USER, "-d", template,
               input=build_batch(spec, approve_auth=True).encode("utf-8"), stdout=output, stderr=output)
    migration_env = {**env, "TRACK_SHARED_ADMIN_DSN": base_url + template,
                     "TRACK_SHARED_AI_DB_PASSWORD": env["TRACK_SHARED_AI_TEST_ROLE_PASSWORD"]}
    # Account role is cluster-wide. All database suites use the same disposable password.
    for stage in ("prepare", "constraints"):
        run_step(f"template-{stage}", [sys.executable, "scripts/merge_ai_database.py", stage],
                 ROOT, migration_env, report, results)
        if not results[f"template-{stage}"]["passed"]:
            raise RuntimeError("Cannot bootstrap shared database template")
    for variable, database in BACKEND_DATABASES.items():
        if variable != "AUTH_MIGRATION_TEST_DATABASE_URL":
            docker("exec", container, "createdb", "-U", DB_USER, "--template", template, database)
        env[variable] = base_url + database
    docker("exec", container, "createdb", "-U", DB_USER, "--template", template, AUTH_V2_TEST_DATABASE)
    # The auth fixture maintains a second ledger for its independent migration tests.
    with (report / "backend-bootstrap.log").open("ab") as output:
        rows = ", ".join(f"('{file.name}')" for file in sorted((ROOT / "backend/migrations").glob("*.sql")))
        docker("exec", container, "psql", "-Xq", "-v", "ON_ERROR_STOP=1",
               "-U", DB_USER, "-d", BACKEND_DATABASES["AUTH_TEST_DATABASE_URL"], "-c",
               "CREATE TABLE public.auth_test_migrations(name text PRIMARY KEY); "
               f"INSERT INTO public.auth_test_migrations(name) VALUES {rows};",
               stdout=output, stderr=output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("database", "backend", "full"), default="database")
    parser.add_argument("--backend-path", action="append", default=[],
                        help="Run a specific file below backend/tests (repeatable with --suite backend)")
    parser.add_argument("--ai-image", default="track-children-ai-service:latest")
    args = parser.parse_args()
    backend_tests = ROOT / "backend/tests"
    selected = [(backend_tests / path).resolve() for path in args.backend_path]
    if selected and (args.suite != "backend" or any(
        not path.is_relative_to(backend_tests) or not path.is_file() or path.suffix != ".py"
        for path in selected
    )):
        parser.error("--backend-path requires --suite backend and a Python test file below backend/tests")
    run_id = uuid4().hex[:12]
    report = ROOT / ".runtime/shared-regression" / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{run_id}"
    report.mkdir(parents=True)
    results = {}
    summary = {"suite": args.suite, "backend_paths": args.backend_path, "results": results}
    env = test_environment()
    password = token_urlsafe(30)
    env["TRACK_SHARED_AI_TEST_ROLE_PASSWORD"] = token_urlsafe(30)
    created = []
    database_container, minio_container = f"track-regression-pg-{run_id}", f"track-regression-minio-{run_id}"
    print(f"Reports: {report}", flush=True)
    try:
        docker("run", "-d", "--rm", "--name", database_container, "-p", "127.0.0.1::5432",
               "-e", f"POSTGRES_USER={DB_USER}", "-e", "POSTGRES_DB=postgres",
               "-e", f"POSTGRES_PASSWORD={password}", PG_IMAGE, stdout=subprocess.DEVNULL)
        created.append(database_container)
        wait_for(lambda: subprocess.run(
            ["docker", "exec", database_container, "pg_isready", "-h", "127.0.0.1", "-U", DB_USER],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0)
        base_url = f"postgresql://{DB_USER}:{password}@127.0.0.1:{host_port(database_container, 5432)}/"
        env["TRACK_SHARED_AI_TEST_DSN"] = base_url + "postgres"
        env["DATABASE_URL"] = base_url + "postgres"
        env["MIGRATION_TEST_CONTAINER"] = database_container
        migration_database = BACKEND_DATABASES["AUTH_MIGRATION_TEST_DATABASE_URL"]
        docker("exec", database_container, "createdb", "-U", DB_USER, migration_database)
        env["AUTH_MIGRATION_TEST_DATABASE_URL"] = base_url + migration_database
        shared_test = str(ROOT / "backend/tests/test_shared_ai_database.py")
        migration_test = str(ROOT / "backend/tests/auth/test_migrate_runner.py")
        # Settings load .env relative to the process directory. Start in this
        # empty report directory so application credentials are never loaded.
        run_step("shared-db", pytest_command([shared_test], report, "shared-db"),
                 report, env, report, results, lambda: backend_counts(report / "shared-db.xml"))
        run_step("migration-runner", pytest_command([migration_test], report, "migration-runner"),
                 report, env, report, results, lambda: backend_counts(report / "migration-runner.xml"))

        if args.suite in ("backend", "full"):
            prepare_backend(database_container, env, report, results, base_url)
            storage_key, storage_password = "regression", token_urlsafe(30)
            docker("run", "-d", "--rm", "--name", minio_container, "-p", "127.0.0.1::9000",
                   "-e", f"MINIO_ROOT_USER={storage_key}", "-e", f"MINIO_ROOT_PASSWORD={storage_password}",
                   "chainguard/minio:latest", "server", "/data", stdout=subprocess.DEVNULL)
            created.append(minio_container)
            port = host_port(minio_container, 9000)
            wait_for(lambda: minio_ready(port))
            env.update(MINIO_ENDPOINT=f"127.0.0.1:{port}", MINIO_PUBLIC_URL=f"http://127.0.0.1:{port}",
                       MINIO_ACCESS_KEY=storage_key, MINIO_SECRET_KEY=storage_password, MINIO_SECURE="false")
            run_step("backend", pytest_command(
                [*(str(path) for path in selected or [backend_tests]),
                 f"--ignore={shared_test}", f"--ignore={migration_test}"], report, "backend"),
                report, env, report, results, lambda: backend_counts(report / "backend.xml"))
        if args.suite == "full":
            docker("exec", database_container, "createdb", "-U", DB_USER, "ai_repository_test")
            ai_url = f"postgresql://{DB_USER}:{password}@127.0.0.1:5432/ai_repository_test"
            ai_cmd = ["docker", "run", "--rm", "--network", f"container:{database_container}",
                      "-e", f"AI_TEST_DATABASE_URL={ai_url}", "-e", "WORKER_ENABLED=false",
                      "-e", "PYTHONDONTWRITEBYTECODE=1", "--entrypoint", "python"]
            for path in ("app", "tests", "migrations"):
                ai_cmd += ["--mount", f"type=bind,source={ROOT / 'ai-service' / path},target=/app/{path},readonly"]
            ai_cmd += ["--mount", f"type=bind,source={report},target=/reports",
                       args.ai_image, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests",
                       "--junitxml=/reports/ai.xml"]
            run_step("ai", ai_cmd, ROOT, env, report, results, lambda: backend_counts(report / "ai.xml"))
            npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
            flutter = shutil.which("flutter.bat" if os.name == "nt" else "flutter")
            if not npm or not flutter:
                raise RuntimeError("Full suite requires npm and Flutter on PATH")
            run_step("admin-test", [npm, "test"], ROOT / "admin-web", env, report, results)
            run_step("admin-build", [npm, "run", "build", "--", "--outDir", str(report / "admin-dist")],
                     ROOT / "admin-web", env, report, results)
            run_step("flutter-test", [flutter, "test", "--no-pub", "--reporter=json"], ROOT / "mobile",
                     env, report, results, lambda: flutter_counts(report / "flutter-test.log"))
            run_step("flutter-analyze", [flutter, "analyze", "--no-pub"], ROOT / "mobile", env, report, results)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        summary["error"] = type(error).__name__
        print(f"Regression stopped ({type(error).__name__}); see the run logs.", file=sys.stderr)
    finally:
        for name in reversed(created):
            stopped = subprocess.run(["docker", "stop", name], capture_output=True)
            if stopped.returncode:
                summary.setdefault("cleanup_failed", []).append(name)
        (report / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0 if results and all(item["passed"] for item in results.values()) and not (
        summary.get("error") or summary.get("cleanup_failed")) else 1


if __name__ == "__main__":
    sys.exit(main())
