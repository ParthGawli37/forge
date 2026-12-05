"""Shared grading pieces: criteria with points and feedback, and the overall result."""

from dataclasses import dataclass

PASS_MARK = 70


@dataclass(frozen=True)
class Criterion:
    name: str
    points: int
    max_points: int
    feedback: str

    @property
    def met(self) -> bool:
        return self.points == self.max_points


@dataclass(frozen=True)
class Grade:
    criteria: tuple[Criterion, ...]

    @property
    def score(self) -> int:
        """0 to 100, rounded down so a pass is always earned."""
        top = sum(c.max_points for c in self.criteria)
        return (sum(c.points for c in self.criteria) * 100) // top if top else 0

    @property
    def passed(self) -> bool:
        return self.score >= PASS_MARK


def check(name: str, ok: bool, max_points: int, good: str, bad: str) -> Criterion:
    return Criterion(name, max_points if ok else 0, max_points, good if ok else bad)


def partial(name: str, got: int, out_of: int, max_points: int, feedback: str) -> Criterion:
    points = (max_points * got) // out_of if out_of else 0
    return Criterion(name, points, max_points, feedback)
