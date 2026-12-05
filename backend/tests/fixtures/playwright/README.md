# Playwright report fixtures

`checkout-report.json` is a real report from Playwright 1.65.2, made from the tiny project in
`sample/` (passing, failing, timed-out, flaky, skipped and `test.fail()` tests, two projects,
one retry). It holds no secrets: the pages are inline HTML.

Regenerate after a Playwright upgrade (from this folder, with the frontend's dependencies):

```bash
cd sample && ln -s ../../../../../frontend/node_modules node_modules
npx playwright test --reporter=json > ../checkout-report.json
```

Expected outcome: 14 tests (6 expected incl. two `test.fail()`, 4 unexpected, 2 flaky, 2 skipped), and 2
distinct failures (coupon total assertion, `#pay-btn` timeout), each in both projects.
