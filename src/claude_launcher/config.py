# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings (config.toml, edited by hand) and state (state.json, changed from the app).

Both live in the data folder: %APPDATA%\\claude-launcher on Windows,
~/.config/claude-launcher elsewhere, or $CLAUDE_LAUNCHER_HOME if set.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from claude_launcher.sessions import norm


def data_dir() -> Path:
    env = os.environ.get("CLAUDE_LAUNCHER_HOME")
    if env:
        return Path(env)
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "claude-launcher"


def toml_str(s: str) -> str:
    return f"'{s}'" if "'" not in s and "\n" not in s else json.dumps(s)


def toml_list(items: list[str]) -> str:
    return "[" + ", ".join(toml_str(i) for i in items) + "]"


CONFIG_TEMPLATE = """\
# Claude launcher settings (edit by hand; favourites and hidden items live in state.json).

# Folders shown as trees. Git repos inside them are found automatically.
roots = {roots}
# Folder names never shown or searched.
skip = ['_archive', '_clutter', '.vscode', '.venv', 'node_modules', '__pycache__']
# How deep to look for git repos below each root.
scan_depth = 3

# Remote Control: every session gets --remote-control "<name_prefix> - <title>".
remote_control = true
# Empty = this computer's name.
name_prefix = ''

# Extra arguments for every claude launch, e.g. ['--model', 'opus'].
claude_args = []

# Windows Terminal window for new tabs: '' = the window the launcher runs in.
window = ''

# Per-folder extras. Key: path relative to the first root (or absolute).
#   [folders.'experiments\\my_repo']
#   claude_args = ['--add-dir', 'other_repo']
"""


@dataclass
class Config:
    roots: list[str]
    skip: list[str] = field(default_factory=list)
    scan_depth: int = 3
    remote_control: bool = True
    name_prefix: str = ""
    claude_args: list[str] = field(default_factory=list)
    window: str = ""
    folders: dict[str, dict] = field(default_factory=dict)  # norm(abs path) -> settings

    def folder_args(self, folder: str) -> list[str]:
        return list(self.folders.get(norm(folder), {}).get("claude_args", []))

    def resolve(self, path: str) -> str:
        """A path from the user: absolute, or relative to the first root."""
        path = os.path.expanduser(path.strip().strip('"'))
        return os.path.normpath(path if os.path.isabs(path) else os.path.join(self.roots[0], path))


def ensure_config(path: Path, default_root: str) -> bool:
    """Write a default config.toml if there is none. Returns True if one was created."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CONFIG_TEMPLATE.format(roots=toml_list([default_root])), encoding="utf-8")
    return True


def load_config(path: Path) -> Config:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    roots = [os.path.normpath(os.path.expanduser(r)) for r in data.get("roots", [])] or [os.getcwd()]
    folders = {}
    for key, val in (data.get("folders") or {}).items():
        p = key if os.path.isabs(key) else os.path.join(roots[0], key)
        folders[norm(p)] = val
    return Config(
        roots=roots,
        skip=list(data.get("skip", [])),
        scan_depth=int(data.get("scan_depth", 3)),
        remote_control=bool(data.get("remote_control", True)),
        name_prefix=data.get("name_prefix") or socket.gethostname().lower(),
        claude_args=list(data.get("claude_args", [])),
        window=data.get("window", ""),
        folders=folders,
    )


class State:
    """Favourites, hidden items and expanded tree nodes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        d: dict = {}
        with contextlib.suppress(OSError, ValueError):  # missing or broken: start empty
            d = json.loads(path.read_text(encoding="utf-8"))
        self.fav_folders: set[str] = set(d.get("favourite_folders", []))
        self.fav_sessions: set[str] = set(d.get("favourite_sessions", []))
        self.hidden_folders: set[str] = set(d.get("hidden_folders", []))
        self.hidden_sessions: set[str] = set(d.get("hidden_sessions", []))
        self.expanded: set[str] = set(d.get("expanded", ["g:fav"]))

    def save(self) -> None:
        d = {
            "favourite_folders": sorted(self.fav_folders),
            "favourite_sessions": sorted(self.fav_sessions),
            "hidden_folders": sorted(self.hidden_folders),
            "hidden_sessions": sorted(self.hidden_sessions),
            "expanded": sorted(self.expanded),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(d, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def toggle(s: set[str], key: str) -> bool:
        """Add or remove key; returns True if it is now in the set."""
        if key in s:
            s.discard(key)
            return False
        s.add(key)
        return True
