# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings (config.toml, edited by hand) and state (state.json, changed from the app).

Both live in the data folder: %APPDATA%\\claude-launcher on Windows,
~/.config/claude-launcher elsewhere, or $CLAUDE_LAUNCHER_HOME if set.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import socket
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from claude_launcher.sessions import DEFAULT_CONFIG_DIR, norm, under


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

# Several Claude accounts, each with its own Claude Code folder (see the README).
# default_account must stay above the first [section].
#   default_account = 'personal'
#   [accounts.personal]              # no config_dir: the normal ~/.claude
#   [accounts.work]
#   config_dir = '~/.claude-work'
#   remote_control = false           # optional, overrides the setting above

# Per-folder extras. Key: path relative to the first root (or absolute).
#   [folders.'experiments\\my_repo']
#   claude_args = ['--add-dir', 'other_repo']
#   account = 'work'                 # for new sessions here and in its subfolders
"""


@dataclass(frozen=True)
class Account:
    """A Claude login. Claude Code keeps the login, settings and sessions of each one in its own folder."""

    name: str
    config_dir: str = ""  # "" = the normal ~/.claude
    remote_control: bool | None = None  # None = the general setting

    @property
    def projects_dir(self) -> Path:
        return (Path(self.config_dir) if self.config_dir else DEFAULT_CONFIG_DIR) / "projects"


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
    accounts: dict[str, Account] = field(default_factory=dict)  # empty = one account, ~/.claude
    default_account: str = ""

    def projects_dirs(self) -> dict[str, Path]:
        """Account name -> where its sessions are."""
        return {a.name: a.projects_dir for a in (self.accounts or {"": Account("")}).values()}

    def folder_account(self, folder: str) -> str:
        """The account for new sessions in folder: set on it or its nearest parent, else the default."""
        n = norm(folder)
        matches = [k for k, v in self.folders.items() if v.get("account") and under(n, k)]
        return self.folders[max(matches, key=len)]["account"] if matches else self.default_account

    def config_dir(self, account: str) -> str | None:
        """CLAUDE_CONFIG_DIR for an account: "" = must be unset, None = no accounts configured, leave it alone."""
        return self.accounts[account].config_dir if self.accounts else None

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


def load_accounts(data: dict) -> tuple[dict[str, Account], str]:
    accounts: dict[str, Account] = {}
    used: dict[str, str] = {}  # folder -> account
    for name, val in (data.get("accounts") or {}).items():
        if not re.fullmatch(r"[\w-]+", name):
            raise ValueError(f"config.toml: account name '{name}' may only have letters, digits, '-' and '_'.")
        d = os.path.expanduser(val.get("config_dir", ""))
        if d and not os.path.isabs(d):
            raise ValueError(f"config.toml: config_dir of account '{name}' must be absolute or start with '~'.")
        # ~/.claude must stay "": with CLAUDE_CONFIG_DIR set to it, Claude Code would read
        # ~/.claude/.claude.json instead of ~/.claude.json
        d = "" if not d or norm(d) == norm(str(DEFAULT_CONFIG_DIR)) else os.path.normpath(d)
        if norm(d) in used:
            raise ValueError(f"config.toml: accounts '{used[norm(d)]}' and '{name}' use the same folder.")
        used[norm(d)] = name
        accounts[name] = Account(name, d, val.get("remote_control"))
    default = data.get("default_account") or next(iter(accounts), "")
    names = [default] + [v["account"] for v in (data.get("folders") or {}).values() if v.get("account")]
    for name in filter(None, names):
        if name not in accounts:
            raise ValueError(f"config.toml: account '{name}' has no [accounts.{name}] section.")
    return accounts, default


def load_config(path: Path) -> Config:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    roots = [os.path.normpath(os.path.expanduser(r)) for r in data.get("roots", [])] or [os.getcwd()]
    folders = {}
    for key, val in (data.get("folders") or {}).items():
        p = key if os.path.isabs(key) else os.path.join(roots[0], key)
        folders[norm(p)] = val
    accounts, default_account = load_accounts(data)
    return Config(
        roots=roots,
        skip=list(data.get("skip", [])),
        scan_depth=int(data.get("scan_depth", 3)),
        remote_control=bool(data.get("remote_control", True)),
        name_prefix=data.get("name_prefix") or socket.gethostname().lower(),
        claude_args=list(data.get("claude_args", [])),
        window=data.get("window", ""),
        folders=folders,
        accounts=accounts,
        default_account=default_account,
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
