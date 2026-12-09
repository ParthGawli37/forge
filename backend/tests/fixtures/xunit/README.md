Result files for the JUnit XML, TestNG and Robot Framework import (QA5). Written by hand to the
formats' published shapes (Surefire 3.0 XSD, pytest's junitxml output, TestNG's
testng-results.xml, Robot Framework 7 output.xml schema 5); they are not captured from real runs.
The Surefire file contains a fake password in system-out on purpose: it must never be stored.

`real-surefire-3.5.2-junit5.xml` is real: Maven 3 with Surefire 3.5.2 and JUnit 5.11.3, run through
`forge-agent suite maven`; only its `<properties>` block (JVM and machine settings) was removed.
