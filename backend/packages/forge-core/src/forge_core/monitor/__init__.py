"""The daily monitor: watched sources, what happened in them, and the checklist (tables ``core_``).

This package is independent of where activity comes from: a host adapter (GitHub, chat exports)
turns it into ``NewItem`` values and ``service.record`` stores them once.
"""
