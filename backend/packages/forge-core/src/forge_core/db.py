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
