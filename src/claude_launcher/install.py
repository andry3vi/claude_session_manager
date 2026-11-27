# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows integration: a Windows Terminal profile and a desktop shortcut."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

PROFILE_NAME = "Claude launcher"


def launcher_command() -> list[str]:
    """How to start this launcher: the .exe itself, or the current Python with -m."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "claude_launcher"]


def fragment_path() -> str:
    return os.path.join(
        os.environ["LOCALAPPDATA"],
        "Microsoft",
        "Windows Terminal",
        "Fragments",
        "ClaudeLauncher",
        "claude-launcher.json",
    )


def install(start_dir: str) -> None:
    """Add a Windows Terminal profile (as a settings fragment) and a desktop shortcut that opens it."""
    profile = {
        "name": PROFILE_NAME,
        "commandline": subprocess.list2cmdline(launcher_command()),
        "startingDirectory": start_dir,
        "tabTitle": PROFILE_NAME,
        "suppressApplicationTitle": True,
        "icon": "\U0001f680",
    }
    frag = fragment_path()
    os.makedirs(os.path.dirname(frag), exist_ok=True)
    with open(frag, "w", encoding="utf-8") as fh:
        json.dump({"profiles": [profile]}, fh, indent=2)
    print(f"Windows Terminal profile written: {frag}")
    print(f"  (restart Windows Terminal to see '{PROFILE_NAME}' in the new-tab menu)")

    wt = shutil.which("wt")
    if not wt:
        print("wt.exe not found: no desktop shortcut created.")
        return
    ps = (
        "$d = [Environment]::GetFolderPath('Desktop'); "
        "$p = Join-Path $d 'Claude launcher.lnk'; "
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); "
        f"$s.TargetPath = '{wt}'; $s.Arguments = '-p \"{PROFILE_NAME}\"'; "
        f"$s.WorkingDirectory = '{start_dir}'; $s.Description = 'Claude Code session launcher'; "
        "$s.Save(); $p"
    )
    out = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    if out.returncode == 0:
        print(f"Desktop shortcut created: {out.stdout.strip()}")
    else:
        print("Couldn't create the desktop shortcut:", out.stderr.strip())


def uninstall() -> None:
    frag = fragment_path()
    if os.path.exists(frag):
        os.remove(frag)
        print(f"Removed {frag}")
    ps = (
        "$p = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Claude launcher.lnk'; "
        "if (Test-Path $p) { Remove-Item $p; $p }"
    )
    out = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    if out.stdout.strip():
        print(f"Removed {out.stdout.strip()}")


def relaunch_in_windows_terminal() -> bool:
    """When the .exe is double-clicked outside Windows Terminal, reopen it in a Windows Terminal tab."""
    wt = shutil.which("wt")
    if not wt or os.environ.get("WT_SESSION"):
        return False
    subprocess.Popen(
        [wt, "-w", "new", "new-tab", "--title", PROFILE_NAME, "--suppressApplicationTitle",
         "-d", os.getcwd(), *launcher_command()],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    return True
