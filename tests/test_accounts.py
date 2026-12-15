# SPDX-License-Identifier: GPL-3.0-or-later
"""Several Claude accounts, each with its own Claude Code folder."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest
from conftest import ID1, ID2, write_session
from test_app import go_to, run

from claude_launcher import terminal
from claude_launcher.app import Launcher, NewSessionScreen
from claude_launcher.config import Account, Config, State, ensure_config, load_config
from claude_launcher.model import Model, format_view
from claude_launcher.sessions import DEFAULT_CONFIG_DIR, move_session, norm, project_dir_for


def load(tmp_path, text):
    f = tmp_path / "config.toml"
    f.write_text(f"roots = ['{tmp_path}']\nname_prefix = 'x'\n{text}", encoding="utf-8")
    return load_config(f)


@pytest.fixture
def two(ws):
    """(model, folder of the work account's projects): ID1 is personal, ID2 is work, both in alpha."""
    work_dir = ws.tmp / "work"
    ws.session(ws.path("alpha"), ID1, title="Home thing")
    write_session(work_dir / "projects", ws.path("alpha"), ID2, title="Office thing")
    cfg = Config(
        roots=[str(ws.root)],
        name_prefix="pc",
        folders={norm(ws.path("group")): {"account": "work"}},
        accounts={"personal": Account("personal"), "work": Account("work", str(work_dir), remote_control=False)},
        default_account="personal",
    )
    index = ws.index({"personal": ws.projects, "work": work_dir / "projects"})
    return Model(cfg, State(ws.tmp / "state.json"), index), work_dir / "projects"


def make_app(ws, model, **kw):
    model.state.expanded |= {"r:" + norm(ws.path(*p)) for p in ((), ("alpha",), ("group",), ("group", "beta"))}
    app = Launcher(model, dry_run=True, **kw)
    notes: list[str] = []
    app.notify = lambda message, **k: notes.append(str(message))
    return app, notes


def test_without_accounts_nothing_changes(tmp_path):
    ensure_config(tmp_path / "config.toml", str(tmp_path))
    cfg = load_config(tmp_path / "config.toml")
    assert cfg.projects_dirs() == {"": DEFAULT_CONFIG_DIR / "projects"}
    assert cfg.folder_account(str(tmp_path)) == ""
    assert cfg.config_dir("") is None
    assert terminal.claude_command(["-n", "a"], cfg.config_dir("")) == "claude '-n' 'a'"


def test_accounts_from_the_config(tmp_path):
    cfg = load(
        tmp_path,
        "default_account = 'personal'\n[accounts.personal]\nconfig_dir = '~/.claude'\n"
        "[accounts.work]\nconfig_dir = '~/.claude-work'\nremote_control = false\n"
        "[folders.office]\naccount = 'work'\n[folders.'office/mine']\naccount = 'personal'\n",
    )
    assert cfg.config_dir("personal") == ""  # ~/.claude is never set explicitly
    assert cfg.config_dir("work") == os.path.normpath(os.path.expanduser("~/.claude-work"))
    assert cfg.accounts["work"].remote_control is False
    assert cfg.folder_account(str(tmp_path / "other")) == "personal"
    assert cfg.folder_account(str(tmp_path / "office" / "repo")) == "work"  # inherited
    assert cfg.folder_account(str(tmp_path / "office" / "mine" / "x")) == "personal"  # nearest wins
    assert cfg.folder_account(str(tmp_path / "office2")) == "personal"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("default_account = 'nope'\n[accounts.work]\n", "no \\[accounts.nope\\]"),
        ("[folders.x]\naccount = 'work'\n", "no \\[accounts.work\\]"),
        ("[accounts.a]\n[accounts.b]\nconfig_dir = '~/.claude'\n", "same folder"),
        ("[accounts.a]\nconfig_dir = 'relative'\n", "absolute"),
        ("[accounts.'a/b']\n", "account name"),
    ],
)
def test_config_mistakes_are_explained(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        load(tmp_path, text)


def test_command_sets_or_clears_the_account():
    assert terminal.claude_command(["x"], r"C:\it's") == r"$env:CLAUDE_CONFIG_DIR = 'C:\it''s'; claude 'x'"
    assert terminal.claude_command(["x"], "") == "$env:CLAUDE_CONFIG_DIR = $null; claude 'x'"


@pytest.mark.skipif(not shutil.which("powershell.exe"), reason="needs Windows PowerShell")
@pytest.mark.parametrize("config_dir", ["", r"C:\it's here"])
def test_powershell_passes_the_account_on(monkeypatch, config_dir):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "inherited")
    command = terminal.claude_command([], config_dir).replace("claude ", "cmd /c set CLAUDE_CONFIG_DIR")
    out = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], capture_output=True, text=True)
    assert out.stdout.strip() == (f"CLAUDE_CONFIG_DIR={config_dir}" if config_dir else "")


def test_sessions_of_both_accounts_and_their_commands(ws, two):
    model, _ = two
    s1, s2 = model.index.sessions[ID1], model.index.sessions[ID2]
    assert (s1.account, s2.account) == ("personal", "work")
    assert "--remote-control" in model.resume_args(s1)[1]
    assert "--remote-control" not in model.resume_args(s2)[1]
    assert "--remote-control" not in model.new_args(ws.path("alpha"), "", ID1, "work")
    lines = format_view(model.build(), {}, "personal").splitlines()
    assert next(x for x in lines if "Office thing" in x).endswith("  work")
    assert not next(x for x in lines if "Home thing" in x).endswith("personal")


def test_move_stays_in_the_account(ws, two):
    model, work_projects = two
    new, _ = move_session(model.index.sessions[ID2], ws.path("group", "beta"))
    assert new.parent == project_dir_for(ws.path("group", "beta"), work_projects)
    model.index.refresh()
    assert model.index.sessions[ID2].account == "work"


def test_resume_and_delete_use_the_session_account(ws, two):
    app, notes = make_app(ws, two[0], trash_dir=ws.tmp / "trash")

    async def script(app, pilot):
        await go_to(app, pilot, "session", "Office thing")
        assert "work" in str(app.stree.cursor_node.label)
        await pilot.press("enter")
        await pilot.pause(0.1)
        assert f"$env:CLAUDE_CONFIG_DIR = '{ws.tmp / 'work'}'; claude '--resume' '{ID2}'" in notes[-1]
        await go_to(app, pilot, "session", "Home thing")
        await pilot.press("enter")
        await pilot.pause(0.1)
        assert f"$env:CLAUDE_CONFIG_DIR = $null; claude '--resume' '{ID1}'" in notes[-1]
        await go_to(app, pilot, "session", "Office thing")
        await pilot.press("delete", "enter")
        await pilot.pause(0.2)
        assert any((ws.tmp / "trash" / "work").rglob(f"{ID2}.jsonl"))

    run(app, script)


def test_new_session_account_can_be_switched(ws, two):
    app, notes = make_app(ws, two[0])

    async def script(app, pilot):
        await go_to(app, pilot, "folder", "beta")  # inside "group", which defaults to work
        await pilot.press("n")
        await pilot.pause(0.1)
        assert isinstance(app.screen, NewSessionScreen) and app.screen.account == "work"
        await pilot.press("enter")
        await pilot.pause(0.1)
        assert f"CLAUDE_CONFIG_DIR = '{ws.tmp / 'work'}'" in notes[-1]
        await pilot.press("n")
        await pilot.pause(0.1)
        await pilot.press("tab", "x", "y", "enter")  # typing still goes to the name
        await pilot.pause(0.1)
        assert "CLAUDE_CONFIG_DIR = $null" in notes[-1] and "'-n' 'xy'" in notes[-1]

    run(app, script)
