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


def ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def new_window_args(start_dir: str) -> list[str]:
    """wt.exe arguments that open a new Windows Terminal window running the launcher."""
    return ["-w", "new", "new-tab", "--title", PROFILE_NAME, "--suppressApplicationTitle", "-d", start_dir,
            *launcher_command()]  # fmt: skip


def shortcut_arguments(start_dir: str) -> str:
    return subprocess.list2cmdline(new_window_args(start_dir))


def shortcut_target(start_dir: str) -> tuple[str, str]:
    """Program and arguments of the desktop shortcut. Without Windows Terminal it starts the launcher
    itself, which opens in a plain console (the .exe moves to Windows Terminal once that is installed)."""
    wt = shutil.which("wt")
    if wt:
        # Not through the profile: Windows Terminal only reads new profiles when it starts, so '-p'
        # would open the default shell until then.
        return wt, shortcut_arguments(start_dir)
    program, *args = launcher_command()
    return program, subprocess.list2cmdline(args)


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
    print(f"  (close every Windows Terminal window once to see '{PROFILE_NAME}' in the new-tab menu)")

    if not shutil.which("wt"):
        print("Windows Terminal (wt.exe) not found: sessions will open in separate console windows, not tabs.")
        print("  To get tabs: winget install --id Microsoft.WindowsTerminal -e")
    target, args = shortcut_target(start_dir)
    ps = (
        "$d = [Environment]::GetFolderPath('Desktop'); "
        "$p = Join-Path $d 'Claude launcher.lnk'; "
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); "
        f"$s.TargetPath = {ps_quote(target)}; $s.Arguments = {ps_quote(args)}; "
        f"$s.WorkingDirectory = {ps_quote(start_dir)}; $s.Description = 'Claude Code session launcher'; "
        f"$s.IconLocation = {ps_quote(launcher_command()[0])}; "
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
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    subprocess.Popen([wt, *new_window_args(os.getcwd())], **quiet)
    return True
