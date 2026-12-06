"""Flaky test detection over HTTP (ADR 0029). Read-only; any workspace member may call it."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from testforge import flakiness_service
from testforge.flakiness.detection import (
    FLAKY_SCORE,
    MIN_EXECUTIONS,
    SUSPECT_SCORE,
    WINDOW,
    Finding,
)

router = APIRouter(prefix="/w/{workspace_id}", tags=["flaky tests"])


class TimelinePointRead(BaseModel):
    run_id: uuid.UUID
    run_name: str
    build: str
    at: datetime
    outcome: Literal["passed", "failed", "retried"]


class SignalsRead(BaseModel):
    retry: float
    same_build: float
    flip: float


class RecommendationRead(BaseModel):
    action: Literal["quarantine", "investigate", "monitor", "fix", "none"]
    text: str


class FlakyFindingRead(BaseModel):
    key: str
    title: str
    browser: str
    location: str
    test_case_id: uuid.UUID | None
    score: int
    verdict: Literal["flaky", "suspect", "failing", "stable", "insufficient"]
    confidence: Literal["low", "medium", "high"]
    executions: int
    passes: int
    failures: int
    retried_passes: int
    transitions: int
    conflicting_builds: int
    signals: SignalsRead
    reasons: list[str]
    hints: list[str]
    recommendation: RecommendationRead
    timeline: list[TimelinePointRead]
    last_at: datetime


class FlakyCountsRead(BaseModel):
    flaky: int
    suspect: int
    failing: int
    stable: int
    insufficient: int


class FlakyRulesRead(BaseModel):
    window: int
    min_executions: int
    flaky_score: int
    suspect_score: int


class FlakinessRead(BaseModel):
    project_id: uuid.UUID
    analysed: int
    counts: FlakyCountsRead
    rules: FlakyRulesRead
    findings: list[FlakyFindingRead]


def finding_read(f: Finding) -> FlakyFindingRead:
    return FlakyFindingRead(
        key=f.key,
        title=f.title,
        browser=f.browser,
        location=f.location,
        test_case_id=uuid.UUID(f.test_case_id) if f.test_case_id else None,
        score=f.score,
        verdict=f.verdict,
        confidence=f.confidence,
        executions=f.executions,
        passes=f.passes,
        failures=f.failures,
        retried_passes=f.retried_passes,
        transitions=f.transitions,
        conflicting_builds=f.conflicting_builds,
        signals=SignalsRead(retry=f.retry_signal, same_build=f.build_signal, flip=f.flip_signal),
        reasons=f.reasons,
        hints=f.hints,
        recommendation=RecommendationRead(
            action=f.recommendation.action, text=f.recommendation.text
        ),
        timeline=[
            TimelinePointRead(
                run_id=uuid.UUID(p.run_id),
                run_name=p.run_name,
                build=p.build,
                at=p.at,
                outcome=p.outcome,
            )
            for p in f.timeline
        ],
        last_at=f.last_at,
    )


@router.get("/projects/{project_id}/flaky-tests")
async def get_flaky_tests(ctx: WorkspaceCtx, db: DbSession, project_id: uuid.UUID) -> FlakinessRead:
    summary = await flakiness_service.project_flakiness(db, ctx.workspace_id, project_id)
    return FlakinessRead(
        project_id=project_id,
        analysed=summary.analysed,
        counts=FlakyCountsRead(**summary.counts),
        rules=FlakyRulesRead(
            window=WINDOW,
            min_executions=MIN_EXECUTIONS,
            flaky_score=FLAKY_SCORE,
            suspect_score=SUSPECT_SCORE,
        ),
        findings=[finding_read(f) for f in summary.findings],
    )
