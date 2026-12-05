"""TESTFORGE: the QA product and FORGE CORE domain pack.

Holds QA domain models (``tf_`` tables), services and the QA domain pack (intents, rules,
plans, knowledge corpus, test-design tools). It never imports ``forge_app``: the application
layer exposes TESTFORGE over HTTP, so TESTFORGE stays free of web concerns.
"""
