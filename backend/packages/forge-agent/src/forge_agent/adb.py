"""Finding Android devices with ADB, so a tester can see what Appium will drive.

BlueStacks ships its own ADB (``HD-Adb.exe``) and listens on ``127.0.0.1:5555`` once
"Android Debug Bridge" is turned on in its settings; ``forge-agent devices --connect
127.0.0.1:5555`` connects it. Only ``devices`` and ``connect`` are ever run: no shell commands.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

_ADDRESS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,252}:\d{1,5}$")  # never an adb flag
_BLUESTACKS = (
    Path(r"C:\Program Files\BlueStacks_nxt\HD-Adb.exe"),
    Path(r"C:\Program Files\BlueStacks\HD-Adb.exe"),
)


class AdbError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Device:
    serial: str
    state: str  # device, offline, unauthorized
    model: str = ""

    @property
    def ready(self) -> bool:
        return self.state == "device"


def find_adb() -> str | None:
    """adb on PATH, in the Android SDK, or BlueStacks' own copy."""
    found = shutil.which("adb")
    if found:
        return found
    for variable in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(variable)
        if root:
            for name in ("adb", "adb.exe"):
                candidate = Path(root) / "platform-tools" / name
                if candidate.is_file():
                    return str(candidate)
    return next((str(p) for p in _BLUESTACKS if p.is_file()), None)


def _adb(adb: str, *args: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            [adb, *args], capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdbError(f"adb {' '.join(args)} failed: {exc}") from None
    if done.returncode != 0:
        raise AdbError((done.stderr or done.stdout).strip()[:300] or "adb failed")
    return done.stdout


def parse_devices(output: str) -> list[Device]:
    devices = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith(("List of devices", "*")):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        model = next((p.split(":", 1)[1] for p in parts[2:] if p.startswith("model:")), "")
        devices.append(Device(parts[0], parts[1], model.replace("_", " ")))
    return devices


def list_devices(adb: str) -> list[Device]:
    return parse_devices(_adb(adb, "devices", "-l"))


def connect(adb: str, address: str) -> str:
    """``adb connect host:port`` (BlueStacks, Wi-Fi debugging). Returns adb's answer."""
    if not _ADDRESS.match(address):
        raise AdbError(f"connect needs host:port such as 127.0.0.1:5555, not {address!r}")
    answer = _adb(adb, "connect", address).strip()
    if "cannot" in answer.lower() or "failed" in answer.lower():
        raise AdbError(answer[:300])
    return answer
