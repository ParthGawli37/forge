import subprocess
import pytest
from forge_agent.adb import _adb

def test_adb_path_with_spaces(monkeypatch):
    captured = {}
    def fake_run(cmd, shell, capture_output, text, timeout, check):
        captured['cmd'] = cmd
        captured['shell'] = shell
        return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")
    monkeypatch.setattr(subprocess, "run", fake_run)
    result = _adb(r"C:\Program Files\adb.exe", "devices")
    assert result == "ok\n"
    assert captured['cmd'] == [r"C:\Program Files\adb.exe", "devices"]
    assert captured['shell'] is False