# Claude launcher

A terminal launcher for [Claude Code](https://claude.com/claude-code) sessions on Windows.
It shows every session on your computer grouped by folder, and opens the one you pick
(or a new one) in a Windows Terminal tab next to the launcher.

```
★ Favourites
Repositories
  experiments
    data_analysis                            2
      + New session
      ● Fit the calibration runs   Tue 17:29  rc
        Plot residuals             29 Oct
  simulation
    field_solver                             4
Folders that no longer exist
```

## Features

- **Sessions by folder.** Git repos under your root folders are found automatically, including
  ones without sessions yet, and expanding a folder lists all its subfolders, so a session can
  start anywhere. New folders can be created from the list. Sessions outside the roots and sessions whose folder was moved
  or deleted get their own groups.
- **Details** for the selected session: status, last activity, branch, worktree, first and last
  prompt, and the exact `claude` command that Enter runs.
- **Open or start sessions** in a new tab of the same Windows Terminal window. New sessions can
  be named. Every launch can add `--remote-control`, so the session is also reachable from
  claude.ai/code and the Claude app.
- **No double opening.** Sessions already running in a tab are marked `●` and are not resumed twice.
- **Favourites, hiding and search** across titles, prompts, branches and folders.
- **Rename or delete a session.** Deleted transcripts go to a trash folder and can be restored.
- **Move a session** to another folder, for repos that were moved or renamed. Claude Code
  finds sessions by the folder they started in, so these could not be resumed otherwise.
- **Several accounts.** Sessions of, say, a personal and a work account appear in one tree, and each
  opens with its own login, at the same time if you like. See [Several accounts](#several-accounts).
- **Fast:** transcripts can be hundreds of MB, so only their start and end are read, and the
  result is cached.

The launcher only changes your sessions when you ask it to:
- **rename** adds a title entry at the end of the transcript, as Claude Code's `/rename` does;
- **delete** moves the transcript (and its folder of subagent transcripts) to
  `%APPDATA%\claude-launcher\trash\`, from where it can be moved back;
- **move** copies a transcript to the new folder and keeps the original as `<id>.jsonl.moved`.

Running sessions can't be renamed, deleted or moved. Hiding a session only affects this list.

## Install

Requirements: Windows 10/11, [Windows Terminal](https://aka.ms/terminal) and Claude Code
(`claude` on the `PATH`).

**Executable:** download `claude-launcher.exe` from the
[releases](../../releases), put it somewhere permanent, then run once:

```powershell
.\claude-launcher.exe --install
```

This adds a **Claude launcher** profile to Windows Terminal and a desktop shortcut. It is optional:
double-clicking the exe also works (it reopens itself in Windows Terminal), and so does a shortcut
you make yourself (right-click the exe, *Send to > Desktop*).

**Updates:** the exe looks for a new release when it starts, at most once a day, and asks before
installing it. The download is checked against the published SHA-256 checksum, and the old version
stays if anything fails. *Check for updates* in the settings (`s`) looks at once;
`check_updates = false` in `config.toml` turns the automatic check off. Versions before 0.4.0 can't
update themselves: close the launcher and replace the exe by hand, once.

**From a clone of this repo** (needs `git` and [uv](https://docs.astral.sh/uv/)): double-click
`update.cmd`. It pulls, builds and tests the exe, and installs it in
`%LOCALAPPDATA%\Programs\claude-launcher`. Run it again to update. `update.cmd -NoPull` skips the pull;
`-Destination <folder>` installs elsewhere.

**With uv:**

```powershell
uv tool install git+https://github.com/andry3vi/claude_session_manager.git
claude-launcher --install
```

## Use

| Key | Action |
| --- | --- |
| ↑ ↓ ← → | move, expand and collapse |
| Enter, double click | resume the session, or start one on **+ New session** |
| n | new session in the selected folder (asks for an optional name; Tab switches account) |
| f | add or remove a favourite (folder or session) |
| h | hide or unhide; `.` shows hidden and empty sessions |
| e, F2 | rename the session |
| Delete | delete the session (after confirming; it goes to the trash folder) |
| a | create a folder inside the selected one (`a\b` creates nested folders) |
| m | move the session so it resumes from another folder |
| / | search (Esc clears) |
| o | open every favourite (a favourite folder opens its latest session) |
| r | rescan folders and sessions |
| s | settings: folders shown, accounts and their login |
| q | quit |

Marks: `●` open in a tab · `◌` just started · `★` favourite · `rc` Remote Control used ·
`wt` ran in a worktree · an account name: belongs to an account other than the default.

Command line:

```text
claude-launcher                     the interface
claude-launcher --list              print the tree
claude-launcher --favourites        open every favourite, no interface (--dry-run to preview)
claude-launcher --move SESSION DIR  move a session (ID, ID prefix or name) to a folder
claude-launcher --install           Windows Terminal profile + desktop shortcut (--uninstall removes them)
```

## Settings

Press `s` to choose the folders shown as trees and the Claude accounts. Changes are saved and applied
at once. Everything else is edited by hand.

Settings are in `%APPDATA%\claude-launcher\config.toml`, created on first start with the
current folder as the root. Set `CLAUDE_LAUNCHER_HOME` to use another folder.

```toml
roots = ['C:\Users\me\Documents\Repositories']   # folders shown as trees
skip = ['_archive', 'node_modules']              # folder names never shown
scan_depth = 3                                   # how deep to look for git repos
remote_control = true                            # add --remote-control "<name_prefix> - <title>"
name_prefix = ''                                 # empty = computer name
claude_args = []                                 # extra arguments for every launch
window = ''                                      # Windows Terminal window; '' = the launcher's
check_updates = true                             # look for a new version at start, once a day

[folders.'apps\backend']                         # per folder, relative to the first root
claude_args = ['--add-dir', 'frontend']
```

Favourites, hidden items and expanded folders are kept in `state.json` next to it.

### Several accounts

Claude Code keeps the login, settings and sessions of an account in one folder, normally
`~/.claude`, and `CLAUDE_CONFIG_DIR` selects another. In the settings (`s`), **Add account** asks for a
name and a folder (by default `~/.claude-<name>`), and **Log in** opens a tab with `claude auth login`
for the selected account (**Log out** ends it). Names are free (`University lab`) and **Rename** changes them later; the
folder and login stay the same. The panel shows who each account is logged in as: check it, because the
login page uses whichever account the browser is signed in to.

By hand: log in to the second account once, in a new PowerShell window:

```powershell
$env:CLAUDE_CONFIG_DIR = "$HOME\.claude-work"
claude auth login --email me@company.com    # add --sso if your company uses it
claude auth status                          # check the email and organization
```

Then describe the accounts in `config.toml`:

```toml
default_account = 'personal'        # above the first [section]; if left out, the first account

[accounts.personal]                 # no config_dir: the normal ~/.claude

[accounts.work]
config_dir = '~/.claude-work'
remote_control = false              # optional; e.g. if the organization hasn't enabled it

[folders.'company']                 # new sessions here and in its subfolders use work
account = 'work'
```

Restart the launcher after editing the file by hand. A session always resumes with the account it was started
in; for a new one, Tab in the dialog switches account. Only the accounts listed are shown, so keep
one without `config_dir` to see the sessions in `~/.claude`. Rename, move and delete stay within the
account (sessions deleted from an account with a `config_dir` go to `trash\<account>\`).

The second folder starts empty: settings, the global `CLAUDE.md`, skills, plugins and MCP servers
are not shared. Copy over `settings.json` and `CLAUDE.md` if you want the same ones.

## Development

```powershell
uv sync                         # environment with the dev tools
uv run claude-launcher          # run from source
uv run pytest                   # tests (the interface is tested headless)
uv run ruff check . ; uv run ruff format .
.\scripts\build_exe.ps1         # dist\claude-launcher.exe, smoke-tested
```

Code layout (`src/claude_launcher`):

| Module | Role |
| --- | --- |
| `sessions.py` | reads and caches `~/.claude/projects`; moving sessions |
| `model.py` | folders and sessions as a tree, search, favourites, commands |
| `app.py` | the Textual interface |
| `settings.py`, `dialogs.py` | the settings panel and small dialogs |
| `terminal.py` | opening Windows Terminal tabs, finding running sessions |
| `update.py` | finding and installing new releases |
| `config.py` | `config.toml` and `state.json` |
| `install.py` | Windows Terminal profile, shortcut, relaunch in Windows Terminal |
| `cli.py` | command line entry point |

Releases: bump `__version__` in `src/claude_launcher/__init__.py`, update `CHANGELOG.md`, then
tag `vX.Y.Z` and push the tag. GitHub Actions tests, builds the exe and the Python packages, and
publishes the release with notes from the changelog.

## Licence

GPL-3.0-or-later. See [LICENSE](LICENSE).

This is an independent project, not made or endorsed by Anthropic.
