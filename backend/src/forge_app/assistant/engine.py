"""Composition of the native engine: FORGE CORE's skills plus product packs.

This is the only place that knows which packs exist. FORGE CORE never imports TESTFORGE.
"""

from typing import Annotated

from fastapi import Depends, Request

from forge_core.engine import Engine
from forge_core.engine.core_skills import core_skills


def build_engine() -> Engine:
    # TESTFORGE's pack joins in M12 when its QA skills exist.
    return Engine(core_skills())


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.assistant
    return engine


EngineDep = Annotated[Engine, Depends(get_engine)]
