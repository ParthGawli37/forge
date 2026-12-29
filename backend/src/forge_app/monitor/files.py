"""The FORGE folder (``Downloads\\Forge`` on the user's PC), where files from chats are saved.

File names come from other people, so every part of a path is rebuilt to be safe on Windows and
can never point outside the folder.
"""

import re
from pathlib import Path, PurePosixPath
from typing import IO

MAX_FILE_BYTES = 200 * 1024 * 1024
# Where the user puts chat exports (``inbox.py``). Files saved from chats never go there.
INBOX = "Inbox"
_CHUNK = 1024 * 1024
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]')
_RESERVED = re.compile(r"^(?:con|prn|aux|nul|com\d|lpt\d)$", re.IGNORECASE)
# Windows runs these on a double click. FORGE never puts them on the user's PC.
_RUNS_ON_WINDOWS = {
    ".exe", ".com", ".bat", ".cmd", ".scr", ".pif", ".msi", ".msp", ".msix", ".appx",
    ".appinstaller", ".cpl", ".hta", ".jar", ".js", ".jse", ".vbs", ".vbe", ".wsf", ".wsh",
    ".ps1", ".psm1", ".lnk", ".url", ".reg", ".scf", ".inf", ".gadget", ".application",
    ".iso", ".img", ".vhd", ".vhdx", ".chm", ".library-ms",
}  # fmt: skip


class FileTooLargeError(Exception):
    pass


def runs_on_windows(name: str) -> bool:
    return PurePosixPath(safe_name(name)).suffix.lower() in _RUNS_ON_WINDOWS


def safe_name(name: str, limit: int = 100) -> str:
    clean = " ".join(_UNSAFE.sub("_", name).split()).strip(". ")
    stem, dot, extension = clean.rpartition(".")
    if not dot or len(extension) > 10:
        stem, dot, extension = clean, "", ""
    if _RESERVED.match(stem.split(".")[0].strip()):
        stem = f"_{stem}"
    stem = stem[: limit - len(dot + extension)].rstrip(". ")
    return f"{stem or 'file'}{dot}{extension}"


class ForgeFolder:
    def __init__(self, root: Path) -> None:
        self.root = root

    def save(self, chat: str, day: str, name: str, source: IO[bytes]) -> tuple[str, int]:
        """Copy a file in and return (path inside the folder, size). Never overwrites."""
        chat_folder = safe_name(chat, 60)
        if chat_folder.casefold() == INBOX.casefold():
            chat_folder = f"{chat_folder} chat"
        safe_day = safe_name(day, limit=60)
        folder = self.root / chat_folder / safe_day
        folder.mkdir(parents=True, exist_ok=True)
        target = self._open_new(folder, safe_name(name))
        size = 0
        try:
            with target.open("wb") as out:
                while chunk := source.read(_CHUNK):
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        raise FileTooLargeError
                    out.write(chunk)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return target.relative_to(self.root).as_posix(), size

    @staticmethod
    def _open_new(folder: Path, name: str) -> Path:
        stem, dot, extension = name.rpartition(".")
        if not dot:
            stem, extension = name, ""
        for n in range(1, 10_000):
            target = folder / (name if n == 1 else f"{stem} ({n}){dot}{extension}")
            try:
                target.touch(exist_ok=False)
            except FileExistsError:
                continue
            return target
        raise OSError("too many files with the same name")

    def find(self, path: str) -> Path | None:
        target = self.root / PurePosixPath(path)
        inside = target.resolve().is_relative_to(self.root.resolve())
        return target if inside and target.is_file() else None

    def delete(self, path: str) -> None:
        """Delete one saved file, and its day and chat folders once they are empty."""
        target = self.find(path)
        if target is None:
            return
        target.unlink(missing_ok=True)
        for folder in list(target.parents)[:2]:
            try:
                folder.rmdir()
            except OSError:
                return  # not empty: it holds other files
