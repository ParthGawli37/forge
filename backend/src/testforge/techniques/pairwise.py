"""All-pairs (pairwise) combination generation with a deterministic IPOG-style algorithm.

Every pair of values from any two parameters appears in at least one row, usually with far
fewer rows than the full Cartesian product. ``uncovered_pairs`` verifies a result.
"""

from collections.abc import Mapping, Sequence
from itertools import combinations, product

from testforge.techniques.boundaries import TechniqueError

MAX_PARAMETERS = 12
MAX_VALUES = 12

type Row = tuple[str, ...]


def _validate(parameters: Mapping[str, Sequence[str]]) -> list[tuple[str, tuple[str, ...]]]:
    if len(parameters) < 2:
        raise TechniqueError("Pairwise needs at least two parameters.")
    if len(parameters) > MAX_PARAMETERS:
        raise TechniqueError(f"At most {MAX_PARAMETERS} parameters, please.")
    items = []
    for name, values in parameters.items():
        unique = tuple(dict.fromkeys(v.strip() for v in values if v.strip()))
        if not unique:
            raise TechniqueError(f"Parameter {name!r} has no values.")
        if len(unique) > MAX_VALUES:
            raise TechniqueError(f"Parameter {name!r} has more than {MAX_VALUES} values.")
        items.append((name, unique))
    return items


def pairwise(parameters: Mapping[str, Sequence[str]]) -> tuple[list[str], list[Row]]:
    """Returns (parameter names, rows). Parameter order is kept; output is deterministic."""
    items = _validate(parameters)
    names = [n for n, _ in items]
    domains = [v for _, v in items]
    # Start with every combination of the first two parameters.
    rows: list[list[str | None]] = [[a, b] for a, b in product(domains[0], domains[1])]
    for k in range(2, len(domains)):
        uncovered = {(i, a, b) for i in range(k) for a in domains[i] for b in domains[k]}
        # Horizontal growth: give each existing row the value covering most new pairs.
        for row in rows:
            best = max(
                domains[k],
                key=lambda v: (
                    sum((i, row[i], v) in uncovered for i in range(k)),
                    -domains[k].index(v),
                ),
            )
            row.append(best)
            uncovered -= {(i, row[i], best) for i in range(k)}
        # Vertical growth: add rows (with wildcards) for pairs still missing.
        extra: list[list[str | None]] = []
        for i, a, b in sorted(
            uncovered, key=lambda p: (p[0], domains[p[0]].index(p[1]), domains[k].index(p[2]))
        ):
            for row in extra:
                if row[k] == b and row[i] is None:
                    row[i] = a
                    break
            else:
                new: list[str | None] = [None] * (k + 1)
                new[i], new[k] = a, b
                extra.append(new)
        rows += extra
    # Fill wildcards with the first value of the parameter (any value keeps coverage).
    final = [tuple(v if v is not None else domains[j][0] for j, v in enumerate(r)) for r in rows]
    return names, list(dict.fromkeys(final))


def uncovered_pairs(
    parameters: Mapping[str, Sequence[str]], rows: Sequence[Row]
) -> set[tuple[int, str, int, str]]:
    domains = [v for _, v in _validate(parameters)]
    needed = {
        (i, a, j, b)
        for i, j in combinations(range(len(domains)), 2)
        for a in domains[i]
        for b in domains[j]
    }
    covered = {(i, r[i], j, r[j]) for r in rows for i, j in combinations(range(len(r)), 2)}
    return needed - covered
