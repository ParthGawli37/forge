"""Composition of the native engine: FORGE CORE's skills plus product packs.

This is the only place that knows which packs exist. FORGE CORE never imports TESTFORGE.
"""

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.engine import Engine, TurnEnv
from forge_core.engine.core_skills import core_skills
from forge_core.knowledge import SERVICE as KNOWLEDGE
from forge_core.knowledge.search import SqlKnowledgeSearcher
from forge_core.knowledge.skill import TOPIC, AskKnowledge
from testforge import knowledge
from testforge.assistant import SqlTestforgeReader, testforge_pack
from testforge.assistant.reader import SERVICE as TESTFORGE


def build_engine() -> Engine:
    ask = AskKnowledge(vocabulary={TOPIC: knowledge.topic_terms()})
    return Engine([*core_skills(), ask], packs=[testforge_pack()])


async def build_env(db: AsyncSession, workspace_id: uuid.UUID) -> TurnEnv:
    """Per-turn services and vocabularies, scoped to the caller's workspace."""
    reader = SqlTestforgeReader(db, workspace_id)
    projects = await reader.projects()
    return TurnEnv(
        services={TESTFORGE: reader, KNOWLEDGE: SqlKnowledgeSearcher(db)},
        vocabularies={"project": [p.name for p in projects]},
    )


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.assistant
    return engine


EngineDep = Annotated[Engine, Depends(get_engine)]
