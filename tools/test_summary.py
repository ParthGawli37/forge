from summary import load_run, summary

RUN = """
name: Checkout
tests:
  - {title: Pay by card, result: passed}
  - {title: Pay by cash, result: failed}
"""


def test_counts_the_tests_that_passed():
    assert summary(load_run(RUN)) == "Checkout: 1 of 2 tests passed"
