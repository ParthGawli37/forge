"""Test-design techniques over HTTP. Stateless calculations for signed-in users: nothing is
stored, so no workspace is involved. Inputs are bounded so a request can't ask for a huge
output; technique rule violations (e.g. min > max) come back as 422 with a plain message."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from forge_app.platform.auth.dependencies import CurrentUser
from testforge.techniques.boundaries import boundary_values, fmt, partitions
from testforge.techniques.decision_table import MAX_CONDITIONS, decision_table
from testforge.techniques.pairwise import MAX_PARAMETERS, MAX_VALUES, pairwise
from testforge.techniques.risk import score_risk

router = APIRouter(prefix="/techniques", tags=["techniques"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Number = Annotated[Decimal, Field(max_digits=24, decimal_places=6)]


class RangeIn(BaseModel):
    min: Number
    max: Number
    step: Annotated[Decimal, Field(gt=0, max_digits=24, decimal_places=6)] = Decimal(1)
    three_point: bool = True


class ValueOut(BaseModel):
    value: str
    valid: bool
    reason: str


class PartitionOut(BaseModel):
    name: str
    min: str | None
    max: str | None
    valid: bool
    representative: str


class PairwiseIn(BaseModel):
    parameters: dict[Name, Annotated[list[Name], Field(min_length=1, max_length=MAX_VALUES)]] = (
        Field(min_length=2, max_length=MAX_PARAMETERS)
    )


class PairwiseOut(BaseModel):
    parameters: list[str]
    rows: list[list[str]]
    all_combinations: int


class DecisionTableIn(BaseModel):
    conditions: list[Name] = Field(min_length=1, max_length=MAX_CONDITIONS)


class RiskIn(BaseModel):
    likelihood: int = Field(ge=1, le=5)
    impact: int = Field(ge=1, le=5)


class RiskOut(BaseModel):
    score: int
    level: str
    advice: str


@router.post("/boundaries", response_model=list[ValueOut])
async def boundaries(body: RangeIn, _: CurrentUser) -> list[ValueOut]:
    values = boundary_values(body.min, body.max, body.step, three_point=body.three_point)
    return [ValueOut(value=fmt(v.value), valid=v.valid, reason=v.reason) for v in values]


@router.post("/partitions", response_model=list[PartitionOut])
async def equivalence_partitions(body: RangeIn, _: CurrentUser) -> list[PartitionOut]:
    return [
        PartitionOut(
            name=p.name,
            min=None if p.low is None else fmt(p.low),
            max=None if p.high is None else fmt(p.high),
            valid=p.valid,
            representative=fmt(p.representative),
        )
        for p in partitions(body.min, body.max, body.step)
    ]


@router.post("/pairwise", response_model=PairwiseOut)
async def pairwise_combinations(body: PairwiseIn, _: CurrentUser) -> PairwiseOut:
    names, rows = pairwise(body.parameters)
    total = 1
    for values in body.parameters.values():
        total *= len(set(values))
    return PairwiseOut(parameters=names, rows=[list(r) for r in rows], all_combinations=total)


@router.post("/decision-table", response_model=list[dict[str, bool]])
async def decision_table_rules(body: DecisionTableIn, _: CurrentUser) -> list[dict[str, bool]]:
    return decision_table(body.conditions)


@router.post("/risk", response_model=RiskOut)
async def risk(body: RiskIn, _: CurrentUser) -> RiskOut:
    result = score_risk(body.likelihood, body.impact)
    return RiskOut(score=result.score, level=result.level, advice=result.advice)
