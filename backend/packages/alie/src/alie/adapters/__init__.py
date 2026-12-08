"""Framework adapters. Each lives in its own module behind an optional extra and is the only
place that imports its framework: Selenium (AL3), Playwright (AL12), Appium (AL13), desktop
(AL14). Every adapter must pass ``alie.testing.contract``."""
