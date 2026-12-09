"""JUnit XML, TestNG and Robot Framework results read into import rows (QA5, ADR 0038)."""

import io
import zipfile
from pathlib import Path

import pytest

from testforge.playwright import drafts
from testforge.playwright.report import ReportError
from testforge.xunit.report import parse

FIXTURES = Path(__file__).parent.parent / "fixtures" / "xunit"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def zipped(*names: str, extra: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.writestr(f"reports/{name}", fixture(name))
        for name, body in (extra or {}).items():
            archive.writestr(name, body)
    return buffer.getvalue()


def by_name(report_tests: list, name: str):  # type: ignore[no-untyped-def]
    return next(t for t in report_tests if t.spec_title == name)


def test_surefire_failures_errors_skips_and_flaky_reruns() -> None:
    report = parse(fixture("TEST-com.shop.CheckoutTest.xml"))
    assert report.tool == "JUnit XML"
    assert [t.spec_title for t in report.tests] == [
        "appliesCoupon",
        "paysWithSavedCard",
        "showsTotal",
        "loadsCart",
        "exportsInvoice",
    ]
    coupon = by_name(report.tests, "appliesCoupon")
    assert coupon.is_failure and coupon.duration_ms == 812
    assert coupon.error is not None
    assert coupon.error.message == "expected: <90.00> but was: <100.00>"
    assert "CheckoutTest.java:42" in coupon.error.stack
    assert coupon.error.location == "CheckoutTest.java:42"
    assert coupon.external_id == "com.shop.CheckoutTest::appliesCoupon"
    assert by_name(report.tests, "paysWithSavedCard").is_failure  # <error> fails too
    flaky = by_name(report.tests, "loadsCart")
    assert (flaky.outcome, flaky.retries, flaky.is_failure) == ("flaky", 1, False)
    assert by_name(report.tests, "exportsInvoice").outcome == "skipped"
    assert report.started_at is not None and report.started_at.tzinfo is not None
    assert report.duration_ms == 812 + 2004 + 120 + 1274


def test_system_out_is_never_read() -> None:
    report = parse(fixture("TEST-com.shop.CheckoutTest.xml"))
    texts = [t.error.stack + t.error.message for t in report.tests if t.error]
    assert not any("hunter2" in text for text in texts)


def test_pytest_junitxml() -> None:
    report = parse(fixture("pytest-junit.xml"))
    assert len(report.tests) == 3
    failed = by_name(report.tests, "test_login_wrong_password")
    assert failed.error is not None
    assert failed.error.message.startswith("AssertionError: assert 'Welcome'")
    assert failed.title_path == ("tests.test_login", "test_login_wrong_password")
    assert failed.error.location == "tests/test_login.py:18"
    assert drafts.rerun_hint(report.tool, failed) == 'Run: pytest -k "test_login_wrong_password"'
    assert report.started_at is not None and report.started_at.utcoffset() is not None


def test_testng_results_skip_passing_setup_and_read_the_exception() -> None:
    report = parse(fixture("testng-results.xml"))
    assert report.tool == "TestNG"
    assert [t.spec_title for t in report.tests] == [
        "viewsOwnBills",
        "reconcilesBankLine",
        "unreconciles",
        "auditTrail",
    ]
    failed = by_name(report.tests, "reconcilesBankLine")
    assert failed.error is not None
    assert failed.error.message.startswith("no such element: Unable to locate element")
    assert "BillsTest.java:88" in failed.error.stack
    assert failed.duration_ms == 3120
    assert by_name(report.tests, "unreconciles").outcome == "skipped"
    hint = drafts.rerun_hint(report.tool, failed)
    assert hint.startswith("Run: mvn test -Dtest=com.tick.BillsTest#reconcilesBankLine")


def test_testng_failed_setup_is_kept() -> None:
    xml = b"""<testng-results><suite name="S"><test name="T"><class name="a.B">
    <test-method is-config="true" name="setUp" status="FAIL" duration-ms="5">
    <exception class="java.lang.IllegalStateException"/></test-method>
    <test-method name="t1" status="SKIP"/></class></test></suite></testng-results>"""
    report = parse(xml)
    setup = report.tests[0]
    assert setup.spec_title == "[setup] setUp" and setup.is_failure
    assert setup.error is not None and setup.error.message == "java.lang.IllegalStateException"


def test_robot_output_names_the_failing_keyword() -> None:
    report = parse(fixture("robot-output.xml"))
    assert (report.tool, report.tool_version) == ("Robot Framework", "7.1.1")
    assert [t.spec_title for t in report.tests] == [
        "Valid Login",
        "Wrong Password Shows Error",
        "Remember Me",
    ]
    failed = by_name(report.tests, "Wrong Password Shows Error")
    assert failed.is_failure and failed.duration_ms == 1200
    assert failed.error is not None
    assert failed.error.message.startswith("Element 'id:error' should have contained")
    assert failed.error.snippet == "Failing keyword: Element Should Contain    id:error    Invalid"
    assert failed.error.location == "sign_in.robot:15"
    assert failed.file == "sign_in.robot" and failed.title_path[-2] == "Sign In"
    assert failed.tags == ("critical",)
    assert failed.external_id == "Tests.Sign In.Wrong Password Shows Error"
    assert by_name(report.tests, "Remember Me").outcome == "skipped"
    assert drafts.rerun_hint(report.tool, failed) == (
        'Run: robot --test "Wrong Password Shows Error" sign_in.robot'
    )


def test_robot_3_times_and_argument_holder() -> None:
    xml = b"""<robot generator="Robot 3.2.2 (Python 3.8)"><suite name="S" source="/t/a.robot">
    <test name="T"><kw name="Fail"><arguments><arg>boom</arg></arguments>
    <status status="FAIL" starttime="20240101 10:00:00.000" endtime="20240101 10:00:01.500"/></kw>
    <status status="FAIL" starttime="20240101 10:00:00.000" endtime="20240101 10:00:02.000">boom
    </status></test><status status="FAIL" starttime="20240101 10:00:00.000" endtime="x"/>
    </suite></robot>"""
    report = parse(xml)
    [test] = report.tests
    assert test.duration_ms == 2000 and test.error is not None
    assert test.error.snippet == "Failing keyword: Fail    boom"
    assert report.started_at is not None and report.started_at.year == 2024


def test_a_zip_of_surefire_files_and_unknown_files() -> None:
    data = zipped(
        "TEST-com.shop.CheckoutTest.xml",
        "testng-results.xml",
        extra={"reports/notes.txt": b"hi", "reports/pom.xml": b"<project/>"},
    )
    report = parse(data)
    assert report.tool == "JUnit XML + TestNG"
    assert len(report.tests) == 9
    assert report.warnings == ["Skipped pom.xml: pom.xml isn't a result file FORGE knows"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not xml", "isn't valid XML"),
        (b"<html/>", "isn't a result file FORGE knows"),
        (
            b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><testsuite>&a;</testsuite>',
            "declares a DTD",
        ),
        (
            b'<!DOCTYPE t SYSTEM "file:///etc/passwd"><testsuite/>',
            "declares a DTD",
        ),
        (b"PK\x03\x04broken", "ZIP file can't be read"),
    ],
)
def test_bad_files_are_refused_with_a_reason(data: bytes, message: str) -> None:
    with pytest.raises(ReportError, match=message):
        parse(data)


def test_a_zip_without_result_files_is_refused() -> None:
    with pytest.raises(ReportError, match="no XML files"):
        parse(zipped(extra={"a.txt": b"x"}))
    with pytest.raises(ReportError, match="No result files could be read"):
        parse(zipped(extra={"pom.xml": b"<project/>"}))


def test_secrets_in_failure_messages_are_redacted() -> None:
    xml = b"""<testsuite name="s"><testcase classname="A" name="t">
    <failure message="login failed password=hunter2 token: abc">trace</failure>
    </testcase></testsuite>"""
    [test] = parse(xml).tests
    assert test.error is not None and "hunter2" not in test.error.message


def test_java_draft_text_names_the_tool_and_the_rerun_command() -> None:
    report = parse(fixture("TEST-com.shop.CheckoutTest.xml"))
    [group, *_] = drafts.group_failures(report.tests)
    text = drafts.draft_for(group, run_name="Nightly", environment="", version="", tool=report.tool)
    assert 'Imported from JUnit XML run "Nightly".' in text.description
    assert "Browsers" not in text.description
    assert text.steps_to_reproduce.startswith("Run: mvn test -Dtest=com.shop.CheckoutTest#")
    assert text.title.endswith("(com.shop.CheckoutTest)")


def test_a_real_surefire_report() -> None:
    """Maven 3 + Surefire 3.5.2 + JUnit 5.11.3, run through forge-agent suite maven."""
    report = parse(fixture("real-surefire-3.5.2-junit5.xml"))
    assert [(t.spec_title, t.outcome) for t in report.tests] == [
        ("appliesCoupon", "unexpected"),
        ("exportsInvoice", "skipped"),
        ("showsTotal", "expected"),
    ]
    failed = report.tests[0]
    assert failed.error is not None and failed.error.location == "CheckoutTest.java:6"
    assert failed.error.message == "total after coupon ==> expected: <90> but was: <100>"


def test_python_and_robot_assertions_are_named_as_such() -> None:
    assert drafts.error_kind("AssertionError: assert 'Welcome' in 'Invalid'", "failed") == (
        "Assertion"
    )
    assert drafts.error_kind("Element 'id:error' should have contained text", "failed") == (
        "Assertion"
    )
    assert drafts.error_kind("Connection refused", "failed") == "Error"


def test_odd_durations_never_break_the_import() -> None:
    xml = b"""<testsuite name="s"><testcase classname="A" name="a" time="-Infinity"/>
    <testcase classname="A" name="b" time="NaN"/><testcase classname="A" name="c" time="-3"/>
    </testsuite>"""
    assert [t.duration_ms for t in parse(xml).tests] == [0, 0, 0]
    huge = b'<testsuite name="s"><testcase classname="A" name="a" time="3000000"/></testsuite>'
    with pytest.raises(ReportError, match="too large to be right"):
        parse(huge)
    with pytest.raises(ReportError, match="too large to be right"):
        parse(huge.replace(b"3000000", b"1e308"))
    testng = b"""<testng-results><suite name="S"><test name="T"><class name="a.B">
    <test-method name="t" status="PASS" duration-ms="2147483648"/></class></test></suite>
    </testng-results>"""
    with pytest.raises(ReportError, match="too large to be right"):
        parse(testng)
    many = b'<testsuite name="s">' + b'<testcase classname="A" name="a" time="2000000"/>' * 2
    report = parse(many + b"</testsuite>")
    assert report.duration_ms is None and "too large to store" in report.warnings[0]


def test_the_test_limit_covers_the_whole_zip(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from testforge.xunit import report as module

    monkeypatch.setattr(module, "MAX_TESTS", 3)
    case = b'<testcase classname="A" name="a"/>'
    two = b'<testsuite name="s">' + case * 2 + b"</testsuite>"
    data = zipped(extra={"a.xml": two, "b.xml": two})
    with pytest.raises(ReportError, match="more than 3 tests"):
        parse(data)


def test_mixed_zip_hints_follow_each_test() -> None:
    report = parse(zipped("robot-output.xml", "testng-results.xml"))
    assert report.tool == "Robot Framework + TestNG"
    testng = by_name(report.tests, "reconcilesBankLine")
    assert drafts.rerun_hint(report.tool, testng).startswith("Run: mvn test")
    robot = by_name(report.tests, "Wrong Password Shows Error")
    assert drafts.rerun_hint(report.tool, robot).startswith("Run: robot --test")
    assert testng.error is not None and testng.error.location == "BillsTest.java:88"


def test_python_results_found_by_their_failure_location() -> None:
    xml = b"""<testsuite name="pytest"><testcase classname="tests.login_test" name="it_logs_in">
    <failure message="assert False">tests/login_test.py:18: AssertionError</failure>
    </testcase></testsuite>"""
    [test] = parse(xml).tests
    assert drafts.rerun_hint("JUnit XML", test) == 'Run: pytest -k "it_logs_in"'
