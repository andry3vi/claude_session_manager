# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding a newer release on GitHub and replacing the .exe with it."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from claude_launcher import __version__

REPO = "andry3vi/claude_session_manager"
EXE, SUMS = "claude-launcher.exe", "SHA256SUMS.txt"
CHECK_EVERY = 24 * 3600  # seconds between automatic checks


@dataclass(frozen=True)
class Release:
    version: str
    notes: str = ""

    @property
    def page(self) -> str:
        return f"https://github.com/{REPO}/releases/tag/v{self.version}"

    def file_url(self, name: str) -> str:
        return f"https://github.com/{REPO}/releases/download/v{self.version}/{name}"


def can_install() -> bool:
    """Only the .exe replaces itself; a Python install is updated with uv or update.cmd."""
    return bool(getattr(sys, "frozen", False))


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


def is_newer(version: str) -> bool:
    return version_key(version) > version_key(__version__)


def fetch(url: str, timeout: float = 15) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "claude-launcher"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def final_url(url: str) -> str:
    """Where url redirects to."""
    request = urllib.request.Request(url, headers={"User-Agent": "claude-launcher"}, method="HEAD")
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.url


def latest_release() -> Release:
    """The newest release. OSError if GitHub can't be reached, ValueError if the answer makes no sense.

    Not through GitHub's API: it allows 60 anonymous requests per hour and IP address, which the
    computers of a university or company share."""
    match = re.search(r"/releases/tag/v(\d+\.\d+\.\d+)$", final_url(f"https://github.com/{REPO}/releases/latest"))
    if not match:
        raise ValueError("no release found on GitHub")
    version, notes = match[1], ""
    if is_newer(version):
        with contextlib.suppress(OSError):  # nice to have
            changelog = fetch(f"https://raw.githubusercontent.com/{REPO}/v{version}/CHANGELOG.md")
            notes = news(changelog.decode("utf-8", "replace"))
    return Release(version, notes)


def news(changelog: str) -> str:
    """The sections of the changelog that are newer than this version."""
    changelog = re.sub(r"(?m)^\[[^\]]+\]: .*$", "", changelog.replace("\r\n", "\n"))  # links at the bottom
    parts = re.split(r"(?m)^## \[(\d+\.\d+\.\d+)\].*$", changelog)[1:]  # version, text, version, text...
    new = [(v, text.strip()) for v, text in zip(parts[::2], parts[1::2], strict=True) if is_newer(v)]
    return "\n\n".join(text if len(new) == 1 else f"{v}\n{text}" for v, text in new)


def fresh_env() -> dict[str, str]:
    """Environment for starting another copy of the .exe: it must unpack itself instead of using our files."""
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def reported_version(exe: Path) -> str:
    out = subprocess.run(
        [str(exe), "--version"],
        env=fresh_env(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return out.stdout.strip()


def install_release(release: Release, exe: Path | None = None) -> None:
    """Download a release, check it and put it in the place of exe. If anything fails (OSError,
    ValueError, SubprocessError) exe is left as it was."""
    exe = exe or Path(sys.executable)
    sums = fetch(release.file_url(SUMS)).decode("utf-8", "replace")
    wanted = next(
        (w[0].lower() for w in map(str.split, sums.splitlines()) if len(w) == 2 and w[1].lstrip("*") == EXE), ""
    )
    data = fetch(release.file_url(EXE), timeout=60)
    if hashlib.sha256(data).hexdigest() != wanted:
        raise ValueError("the download doesn't match its published checksum")
    stamp = time.strftime("%Y%m%d%H%M%S")
    new = exe.with_name(f"{exe.stem}-{stamp}.new.exe")
    old = exe.with_name(f"{exe.stem}-{stamp}.old.exe")
    try:
        new.write_bytes(data)
        if reported_version(new) != f"claude-launcher {release.version}":
            raise ValueError("the downloaded version doesn't start")
        os.rename(exe, old)  # Windows doesn't overwrite a running exe, but it can be renamed
        try:
            os.rename(new, exe)
        except OSError:
            os.rename(old, exe)
            raise
    finally:
        with contextlib.suppress(OSError):
            new.unlink(missing_ok=True)


def remove_leftovers(exe: Path | None = None) -> None:
    """Delete the versions replaced by earlier updates (those still running can't be, and stay)."""
    exe = exe or Path(sys.executable)
    for kind in ("old", "new"):
        for f in exe.parent.glob(f"{exe.stem}-*.{kind}.exe"):
            with contextlib.suppress(OSError):
                f.unlink()


def restart() -> int:
    """Run the new version in this same tab, and return its exit code when it is closed."""
    return subprocess.call([sys.executable, *sys.argv[1:]], env=fresh_env())
