import forge_app
import forge_core


def test_app_and_core_import_together() -> None:
    assert forge_app.__version__ == "0.1.0"
    assert forge_core.__version__ == "0.1.0"
