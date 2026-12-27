"""FORGE CORE: product-independent intelligence and agent harness.

This package must never import ``forge_app`` (which includes TESTFORGE), and never a web or
database framework. Both rules are enforced by import-linter in CI; see ``backend/.importlinter``.

It never calls an AI model: replies come from FORGE's own engine.
"""

__version__ = "0.1.0"
