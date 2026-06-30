from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

from sqlalchemy import text


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import Settings, get_settings
from db.app_mysql import check_app_connection, create_app_engine, render_app_table_sql


@dataclass(frozen=True)
class DryRunPlan:
    table_prefix: str
    statement_count: int
    will_modify_database: bool
    message: str
    statements: tuple[str, ...]


def build_dry_run_plan(table_prefix: str) -> DryRunPlan:
    statements = tuple(render_app_table_sql(table_prefix))
    return DryRunPlan(
        table_prefix=table_prefix,
        statement_count=len(statements),
        will_modify_database=False,
        message="Dry run only: no database tables will be created or modified.",
        statements=statements,
    )


def execute_app_table_sql(app_engine, statements: list[str] | tuple[str, ...], execute: bool = False) -> int:
    if not execute:
        return 0
    executed = 0
    with app_engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
            executed += 1
    return executed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Preview or create literature-kb application tables.")
    parser.add_argument("--show-sql", action="store_true", help="Print CREATE TABLE statements.")
    parser.add_argument(
        "--skip-connection",
        action="store_true",
        help="Skip APP_DATABASE_URL SELECT 1 connectivity check.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually execute CREATE TABLE IF NOT EXISTS statements.",
    )
    args = parser.parse_args(argv)

    settings: Settings = get_settings()
    plan = build_dry_run_plan(settings.app_table_prefix)

    if args.execute:
        print("Execute mode: CREATE TABLE IF NOT EXISTS statements will be applied.")
    else:
        print(plan.message)
    print(f"Table prefix: {plan.table_prefix}")
    print(f"Planned statements: {plan.statement_count}")

    if not args.skip_connection:
        status = check_app_connection(settings)
        if not status.ok:
            print(f"APP_DATABASE_URL connectivity: FAILED ({status.error_type})")
            return 1
        print(f"APP_DATABASE_URL connectivity: OK (SELECT 1 = {status.select_one})")

    if args.show_sql:
        for index, statement in enumerate(plan.statements, start=1):
            print(f"\n-- Statement {index}\n{statement}")

    if args.execute:
        app_engine = create_app_engine(settings)
        try:
            executed = execute_app_table_sql(app_engine, plan.statements, execute=True)
        finally:
            app_engine.dispose()
        print(f"Executed statements: {executed}")
    else:
        print("Executed statements: 0")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
