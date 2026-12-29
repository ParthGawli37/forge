"""Registry of every ORM model, so Alembic sees the full schema.

Each feature module's models must be imported here. If a model is missing, autogenerate
would propose dropping its table, and CI's `alembic check` would fail.
"""

from forge_app.platform.actors.models import Actor, ActorGrant, ActorToken
from forge_app.platform.auth.models import OAuthState, Session, User, UserIdentity
from forge_app.platform.workspaces.models import Membership, Workspace
from forge_core.activity.models import ActivityEvent, TimeEntry
from forge_core.conversation.models import Conversation, Message, Preference
from forge_core.db import Base
from forge_core.knowledge.models import KbArticle, KbChunk
from forge_core.monitor.models import (
    ChatAlerts,
    ChatInbox,
    ChecklistItem,
    Phone,
    SeenMessage,
    TaskList,
    WatchFile,
    WatchItem,
    WatchSource,
)
from forge_core.runtime.models import AgentRun, AgentStep, ApprovalRequest, AuditEvent
from testforge.models import (
    Defect,
    DefectAttachment,
    Document,
    DocumentPassage,
    DocumentVersion,
    LearningAttempt,
    Project,
    Suite,
    TestCase,
    TestResult,
    TestRun,
)

metadata = Base.metadata

__all__ = [
    "ActivityEvent",
    "Actor",
    "ActorGrant",
    "ActorToken",
    "AgentRun",
    "AgentStep",
    "ApprovalRequest",
    "AuditEvent",
    "ChatAlerts",
    "ChatInbox",
    "ChecklistItem",
    "Conversation",
    "Defect",
    "DefectAttachment",
    "Document",
    "DocumentPassage",
    "DocumentVersion",
    "KbArticle",
    "KbChunk",
    "LearningAttempt",
    "Membership",
    "Message",
    "OAuthState",
    "Phone",
    "Preference",
    "Project",
    "SeenMessage",
    "Session",
    "Suite",
    "TaskList",
    "TestCase",
    "TestResult",
    "TestRun",
    "TimeEntry",
    "User",
    "UserIdentity",
    "WatchFile",
    "WatchItem",
    "WatchSource",
    "Workspace",
    "metadata",
]
