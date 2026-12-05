"""The declarative base every FORGE table inherits from, shared by core, products and the app.

Table names are prefixed by owner (ADR-002 of the MVP scope): ``core_`` for FORGE CORE,
``tf_`` for TESTFORGE, ``app_`` for the application layer (users, workspaces, sessions).
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Deterministic constraint names. Without them Postgres invents names, and Alembic
# cannot reliably find a constraint again to alter or drop it in a later migration.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# Row-level security for workspace-owned tables (MVP ADR-003). FORGE CORE treats the workspace
# id as an opaque tenant id read from a transaction-local setting.
WORKSPACE_SETTING = "app.workspace_id"
_CURRENT_WORKSPACE = f"NULLIF(current_setting('{WORKSPACE_SETTING}', true), '')::uuid"


def enable_workspace_rls_sql(table: str) -> list[str]:
    """SQL for a migration: rows are visible and writable only inside their own workspace.

    With no workspace set, the setting is NULL and no row matches, so access fails closed.
    """
    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"CREATE POLICY workspace_isolation ON {table} "
        f"USING (workspace_id = {_CURRENT_WORKSPACE}) "
        f"WITH CHECK (workspace_id = {_CURRENT_WORKSPACE})",
    ]


def disable_workspace_rls_sql(table: str) -> list[str]:
    return [
        f"DROP POLICY IF EXISTS workspace_isolation ON {table}",
        f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY",
    ]
