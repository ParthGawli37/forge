"""Deliberate violation: proves CI rejects FORGE CORE importing TESTFORGE. Never merge."""

import forge_app.testforge  # noqa: F401
