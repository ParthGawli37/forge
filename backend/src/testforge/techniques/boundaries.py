"""Boundary value analysis and equivalence partitioning for an ordered numeric range."""

from dataclasses import dataclass
from decimal import Decimal

from forge_core.errors import InvalidError

MAX_SPAN_DIGITS = 18


class TechniqueError(InvalidError):
    """The input cannot be used by the technique; the message says why, in plain words."""


@dataclass(frozen=True, slots=True)
class TestValue:
    value: Decimal
    valid: bool
    reason: str


@dataclass(frozen=True, slots=True)
class Partition:
    name: str
    low: Decimal | None  # None: unbounded
    high: Decimal | None
    valid: bool
    representative: Decimal


def _check(low: Decimal, high: Decimal, step: Decimal) -> None:
    if step <= 0:
        raise TechniqueError("The step must be greater than zero.")
    if low > high:
        raise TechniqueError(f"The minimum ({low}) is greater than the maximum ({high}).")
    if max(abs(low), abs(high)).adjusted() >= MAX_SPAN_DIGITS:
        raise TechniqueError("The range is too large.")


def boundary_values(
    low: Decimal, high: Decimal, step: Decimal = Decimal(1), *, three_point: bool = False
) -> list[TestValue]:
    """Two-point BVA: min-step, min, max, max+step. Three-point adds min+step and max-step.

    ``step`` is the smallest meaningful change (1 for whole numbers, 0.01 for money)."""
    _check(low, high, step)
    values = [
        TestValue(low - step, False, "just below the minimum"),
        TestValue(low, True, "the minimum"),
    ]
    if three_point:
        values.append(TestValue(low + step, low + step <= high, "just above the minimum"))
        values.append(TestValue(high - step, high - step >= low, "just below the maximum"))
    values += [
        TestValue(high, True, "the maximum"),
        TestValue(high + step, False, "just above the maximum"),
    ]
    seen: set[Decimal] = set()
    unique = []
    for v in values:  # a one-value range (min == max) would repeat values
        if v.value not in seen:
            seen.add(v.value)
            unique.append(v)
    return sorted(unique, key=lambda v: v.value)


def partitions(low: Decimal, high: Decimal, step: Decimal = Decimal(1)) -> list[Partition]:
    """Three partitions: below the range (invalid), the range (valid), above it (invalid)."""
    _check(low, high, step)
    middle = low + ((high - low) / 2 // step) * step
    return [
        Partition("below the minimum", None, low - step, False, low - step * 10),
        Partition("within the range", low, high, True, middle),
        Partition("above the maximum", high + step, None, False, high + step * 10),
    ]


def fmt(value: Decimal) -> str:
    """5 not 5.00, 0.5 not 5E-1."""
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text
