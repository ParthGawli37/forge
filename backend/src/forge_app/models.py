"""Registry of every ORM model, so Alembic sees the full schema.

Each feature module's models must be imported here. If a model is missing, autogenerate
would propose dropping its table, and CI's `alembic check` would fail.
"""

from forge_app.platform.auth.models import Session, User
from forge_core.db import Base

metadata = Base.metadata

__all__ = ["Session", "User", "metadata"]
