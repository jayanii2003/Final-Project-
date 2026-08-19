"""
Lightweight schema reconciliation.

``Base.metadata.create_all`` creates missing *tables* but never adds missing
*columns* to a table that already exists. That is a real trap here: the
repository ships a populated ``aeg_database.db`` created before the biometric,
Firebase, RL and adaptive columns existed, so booting against it fails with
``no such column: users.firebase_uid`` — and the failure only appears when
running on a pre-existing database, never in tests that build a fresh one.

This module closes that gap by diffing the mapped models against the live
database and issuing ``ALTER TABLE ... ADD COLUMN`` for anything absent. It is a
deliberate substitute for Alembic, not a replacement: it handles the *additive*
drift this project actually produces (new nullable columns carrying defaults) and
refuses to guess at anything destructive.

What it does
    * create missing tables
    * add missing columns, with their default value
    * report exactly what changed

What it deliberately does not do
    * drop or rename columns or tables
    * change a column's type
    * add a NOT NULL column with no default to a populated table — impossible to
      satisfy for existing rows, so it is reported and skipped instead
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


@dataclass
class MigrationReport:
    """What reconciliation changed."""

    tables_created: List[str] = field(default_factory=list)
    columns_added: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.tables_created or self.columns_added)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tablesCreated": self.tables_created,
            "columnsAdded": self.columns_added,
            "skipped": self.skipped,
            "changed": self.changed,
        }


def _literal_default(column: Any) -> Optional[str]:
    """Render a column's Python-side default as a SQL literal.

    Only simple scalars are rendered. Callable defaults (``timestamp_str`` and
    friends) are intentionally not evaluated here: backfilling every existing row
    with the migration's run-time would fabricate history. Those columns are
    added as NULL and populated on next write.
    """
    default = getattr(column, "default", None)
    if default is None or getattr(default, "is_callable", False):
        return None

    value = getattr(default, "arg", None)
    if callable(value) or value is None:
        return None

    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("'", "''")
        return f"'{escaped}'"
    return None


def _column_ddl(column: Any, engine: Engine) -> str:
    """Build the ``ADD COLUMN`` fragment for one column."""
    type_sql = column.type.compile(dialect=engine.dialect)
    parts = [f'"{column.name}"', type_sql]

    literal = _literal_default(column)
    if literal is not None:
        parts.append(f"DEFAULT {literal}")

    # NOT NULL is only safe when a default exists to satisfy existing rows.
    if not column.nullable and literal is not None:
        parts.append("NOT NULL")

    return " ".join(parts)


def ensure_schema(engine: Engine, metadata: Any) -> MigrationReport:
    """Reconcile the database with the mapped models.

    Safe to call on every startup: it is a no-op once the schema matches.
    """
    report = MigrationReport()

    # 1. Create anything entirely missing.
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    missing_tables = [
        name for name in metadata.tables if name not in existing_tables
    ]
    if missing_tables:
        metadata.create_all(bind=engine)
        report.tables_created = sorted(missing_tables)
    else:
        # Still call create_all — cheap, and covers indexes on fresh databases.
        metadata.create_all(bind=engine)

    # 2. Diff columns on tables that already existed.
    inspector = inspect(engine)  # refresh after any DDL above
    for table_name, table in metadata.tables.items():
        if table_name in missing_tables:
            continue  # just created from the model — already correct

        try:
            live_columns = {
                col["name"] for col in inspector.get_columns(table_name)
            }
        except Exception as exc:  # noqa: BLE001 - keep going for other tables
            report.skipped.append(f"{table_name}: could not inspect ({exc})")
            continue

        for column in table.columns:
            if column.name in live_columns:
                continue

            literal = _literal_default(column)
            if not column.nullable and literal is None:
                report.skipped.append(
                    f"{table_name}.{column.name}: NOT NULL with no default — "
                    f"add it manually or recreate the table"
                )
                continue

            statement = (
                f'ALTER TABLE "{table_name}" '
                f"ADD COLUMN {_column_ddl(column, engine)}"
            )
            try:
                # DDL runs in its own transaction so one failure cannot abort the
                # rest of the reconciliation.
                with engine.begin() as connection:
                    connection.exec_driver_sql(statement)
                report.columns_added.append(f"{table_name}.{column.name}")
            except Exception as exc:  # noqa: BLE001
                report.skipped.append(f"{table_name}.{column.name}: {exc}")

    if report.changed:
        logger.info(
            "Schema reconciled — %d table(s) created, %d column(s) added",
            len(report.tables_created),
            len(report.columns_added),
        )
        for column in report.columns_added:
            logger.info("  + %s", column)
    if report.skipped:
        for item in report.skipped:
            logger.warning("Schema reconciliation skipped %s", item)

    return report
