"""FORGE application layer: settings, auth, workspaces and HTTP routers.

Wires FORGE CORE and TESTFORGE together (ADR-002 of the MVP scope calls this layer ``app``).
    platform/   cross-cutting services: database sessions, errors, logging, health, auth
    main.py     composition root that builds the FastAPI app
"""

__version__ = "0.1.0"
