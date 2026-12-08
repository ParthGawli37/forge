"""FORGE QA agent: runs plain-language test scenarios in a live browser on the tester's computer.

Independent of the FORGE backend (ADR 0035): it never imports forge_core, testforge or
forge_app, so it can be installed on its own with ``uv tool install``.
"""

__version__ = "0.0.1"
