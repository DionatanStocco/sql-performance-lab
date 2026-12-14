"""Apply the versioned database schema migrations using the local Compose stack."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIGRATION_VERSION = "001"
MIGRATION_FILES = {
    "postgres": PROJECT_ROOT / "database/migrations/postgres/V001__enterprise_schema.sql",
    "mysql": PROJECT_ROOT / "database/migrations/mysql/V001__enterprise_schema.sql",
    "oracle": PROJECT_ROOT / "database/migrations/oracle/V001__enterprise_schema.sql",
}


def load_env() -> Dict[str, str]:
    """Read the simple KEY=VALUE entries used by this project's local .env file."""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.is_file():
        raise RuntimeError("Missing .env. Copy .env.example to .env and set local passwords first.")

    values: Dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key.strip()] = value
    return values


def required(values: Dict[str, str], key: str) -> str:
    value = values.get(key, "").strip()
    if not value:
        raise RuntimeError("Set %s in .env before running the migrations." % key)
    return value


def run_sql(
    database: str,
    sql: str,
    values: Dict[str, str],
    *,
    sysdba: bool = False,
    transactional: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run SQL in the matching Compose container without putting passwords in arguments."""
    if database == "postgres":
        command = [
            "docker", "compose", "exec", "-T", "postgres", "psql",
            "--no-psqlrc", "--set", "ON_ERROR_STOP=1", "--tuples-only", "--no-align",
            "--username", values.get("POSTGRES_USER", "sql_lab"),
            "--dbname", values.get("POSTGRES_DB", "sql_lab"),
        ]
        if transactional:
            command.append("--single-transaction")
        input_sql = sql
    elif database == "mysql":
        shell_command = (
            'MYSQL_PWD="$MYSQL_PASSWORD" exec mysql --protocol=TCP '
            '--user="$MYSQL_USER" --database="$MYSQL_DATABASE" '
            '--batch --skip-column-names'
        )
        command = ["docker", "compose", "exec", "-T", "mysql", "sh", "-c", shell_command]
        input_sql = sql
    elif database == "oracle":
        app_user = required(values, "ORACLE_APP_USER").upper()
        app_password = required(values, "ORACLE_APP_PASSWORD")
        if not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,29}", app_user):
            raise RuntimeError("ORACLE_APP_USER must be a simple Oracle identifier (letters, digits, _, $, #).")
        if not re.fullmatch(r"[A-Za-z0-9_$#]{1,30}", app_password):
            raise RuntimeError("ORACLE_APP_PASSWORD must use letters, digits, _, $, or # for SQL*Plus input.")
        if sysdba:
            admin_password = required(values, "ORACLE_PASSWORD")
            if not re.fullmatch(r"[A-Za-z0-9_$#]{1,30}", admin_password):
                raise RuntimeError("ORACLE_PASSWORD must use letters, digits, _, $, or # for SQL*Plus input.")
            connect = "CONNECT SYS/%s@//localhost:1521/FREE AS SYSDBA" % admin_password
        else:
            connect = "CONNECT %s/%s@//localhost:1521/FREEPDB1" % (app_user, app_password)
        command = ["docker", "compose", "exec", "-T", "oracle", "bash", "-lc", "sqlplus -s /nolog"]
        input_sql = (
            "WHENEVER SQLERROR EXIT SQL.SQLCODE\n"
            "SET HEADING OFF FEEDBACK OFF PAGESIZE 0 VERIFY OFF ECHO OFF\n"
            + connect + "\n"
            + sql.rstrip() + "\nEXIT;\n"
        )
    else:
        raise ValueError("Unsupported database: %s" % database)

    result = subprocess.run(
        command,
        cwd=str(PROJECT_ROOT),
        input=input_sql,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        details = (result.stderr or result.stdout).strip()
        raise RuntimeError("%s SQL command failed: %s" % (database, details))
    return result


def read_count(database: str, query: str, values: Dict[str, str], *, sysdba: bool = False) -> int:
    result = run_sql(database, query, values, sysdba=sysdba)
    matches = re.findall(r"(?m)^\s*(\d+)\s*$", result.stdout)
    if not matches:
        raise RuntimeError("Could not read a numeric result from %s." % database)
    return int(matches[-1])


def ensure_oracle_app_user(values: Dict[str, str]) -> None:
    username = required(values, "ORACLE_APP_USER").upper()
    password = required(values, "ORACLE_APP_PASSWORD")
    if not re.fullmatch(r"[A-Z][A-Z0-9_$#]{0,29}", username):
        raise RuntimeError("ORACLE_APP_USER must be a simple Oracle identifier (letters, digits, _, $, #).")
    if not re.fullmatch(r"[A-Za-z0-9_$#]{1,30}", password):
        raise RuntimeError("ORACLE_APP_PASSWORD must use letters, digits, _, $, or # for SQL*Plus input.")

    user_exists = read_count(
        "oracle",
        "SELECT COUNT(*) FROM DBA_USERS WHERE USERNAME = '%s';" % username,
        values,
        sysdba=True,
    )
    if user_exists:
        statement = "ALTER USER %s IDENTIFIED BY %s CONTAINER=ALL;\n" % (username, password)
    else:
        statement = (
            'ALTER SESSION SET "_ORACLE_SCRIPT" = TRUE;\n'
            "CREATE USER %s IDENTIFIED BY %s DEFAULT TABLESPACE USERS TEMPORARY TABLESPACE TEMP CONTAINER=ALL;\n"
            % (username, password)
        )
    statement += (
        "GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE VIEW, CREATE PROCEDURE, CREATE TRIGGER "
        "TO %s CONTAINER=ALL;\n"
        "ALTER USER %s QUOTA UNLIMITED ON USERS CONTAINER=ALL;\n"
        % (username, username)
    )
    run_sql("oracle", statement, values, sysdba=True)


def migration_is_applied(database: str, values: Dict[str, str]) -> bool:
    if database == "postgres":
        table_query = (
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_name = 'schema_migrations';"
        )
        version_query = "SELECT COUNT(*) FROM schema_migrations WHERE version = '%s';" % MIGRATION_VERSION
    elif database == "mysql":
        table_query = (
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name = 'schema_migrations';"
        )
        version_query = "SELECT COUNT(*) FROM schema_migrations WHERE version = '%s';" % MIGRATION_VERSION
    else:
        table_query = "SELECT COUNT(*) FROM USER_TABLES WHERE TABLE_NAME = 'SCHEMA_MIGRATIONS';"
        version_query = "SELECT COUNT(*) FROM schema_migrations WHERE version = '%s';" % MIGRATION_VERSION

    if read_count(database, table_query, values) == 0:
        return False
    return read_count(database, version_query, values) == 1


def apply_migrations(values: Dict[str, str], *, status_only: bool = False) -> List[str]:
    if not status_only:
        ensure_oracle_app_user(values)
    messages: List[str] = []
    for database, migration_path in MIGRATION_FILES.items():
        applied = migration_is_applied(database, values)
        if applied:
            message = "%s: migration %s is already applied." % (database, MIGRATION_VERSION)
        elif status_only:
            message = "%s: migration %s is pending." % (database, MIGRATION_VERSION)
        else:
            sql = migration_path.read_text(encoding="utf-8")
            run_sql(database, sql, values, transactional=(database == "postgres"))
            message = "%s: applied migration %s." % (database, MIGRATION_VERSION)
        print(message)
        messages.append(message)
    return messages


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Apply or inspect the SQL Performance Lab schema migrations.")
    parser.add_argument("--status", action="store_true", help="Show migration status without applying pending versions.")
    args = parser.parse_args(argv)
    try:
        apply_migrations(load_env(), status_only=args.status)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print("Migration failed: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
