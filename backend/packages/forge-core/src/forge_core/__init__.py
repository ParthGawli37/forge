"""FORGE CORE: product-independent intelligence and agent harness.

This package must never import ``forge_app`` (which includes TESTFORGE), and never a web or
database framework. Both rules are enforced by import-linter in CI; see ``backend/.importlinter``.

Public modules:
    forge_core.providers  the ModelProvider contract and its provider-neutral types
    forge_core.testing    test doubles (FakeProvider)
"""

__version__ = "0.1.0"
