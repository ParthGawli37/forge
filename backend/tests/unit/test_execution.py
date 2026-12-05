"""Run counting rules: what counts as executed and how the pass rate is computed."""

from testforge.execution import RunCounts


def counts(**kw: int) -> RunCounts:
    base = {"untested": 0, "passed": 0, "failed": 0, "blocked": 0, "skipped": 0}
    base.update(kw)
    return RunCounts(total=sum(base.values()), **base)


def test_nothing_executed_has_no_pass_rate() -> None:
    c = counts(untested=4)
    assert c.executed == 0 and c.pass_rate is None


def test_skipped_counts_as_executed_but_not_in_pass_rate() -> None:
    c = counts(passed=1, failed=1, skipped=2, untested=1)
    assert c.executed == 4
    assert c.pass_rate == 0.5


def test_only_skipped_has_no_pass_rate() -> None:
    assert counts(skipped=3).pass_rate is None


def test_blocked_lowers_pass_rate() -> None:
    assert counts(passed=2, blocked=1).pass_rate == 0.6667
