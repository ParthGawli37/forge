"""Registry of every ORM model, so Alembic sees the full schema.

Each feature module's models must be imported here. If a model is missing, autogenerate
would propose dropping its table, and CI's `alembic check` would fail.
"""

from forge_app.platform.auth.models import Session, User
from forge_app.platform.workspaces.models import Membership, Workspace
from forge_core.conversation.models import Conversation, Message, Preference
from forge_core.db import Base
from forge_core.knowledge.models import KbArticle, KbChunk
from testforge.models import Project, Suite, TestCase

metadata = Base.metadata

__all__ = [
    "Conversation",
    "KbArticle",
    "KbChunk",
    "Membership",
    "Message",
    "Preference",
    "Project",
    "Session",
    "Suite",
    "TestCase",
    "User",
    "Workspace",
    "metadata",
]
