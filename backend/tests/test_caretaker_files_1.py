import io
import os
from pathlib import Path
import pytest

from forge_app.monitor.files import ForgeFolder

@pytest.fixture
def root(tmp_path):
    return tmp_path

def test_save_prevents_path_traversal(root):
    folder = ForgeFolder(Path(root))
    # Attempt to traverse outside the root using the day parameter
    malicious_day = "../outside"
    chat = "testchat"
    name = "file.txt"
    data = io.BytesIO(b"hello world")
    rel_path, size = folder.save(chat, malicious_day, name, data)
    # The returned relative path must not contain ".."
    assert ".." not in rel_path
    # The file must exist inside the root directory, not outside
    saved_path = Path(root) / rel_path
    assert saved_path.is_file()
    # Ensure no file was created outside the root
    outside_path = Path(root).parent / "outside" / "file.txt"
    assert not outside_path.exists()
