# SPDX-License-Identifier: GPL-3.0-or-later
"""The settings panel and the changes it makes to config.toml."""

from __future__ import annotations

import json
import os
import subprocess
from functools import partial

import pytest
from conftest import ID1, ID2, write_session
from test_app import run

from claude_launcher import terminal
from claude_launcher.app import Launcher
from claude_launcher.config import (
    add_account,
    add_root,
    edit_config,
    ensure_config,
    load_config,
    remove_account,
    remove_root,
    rename_account,
    set_default_account,
)
from claude_launcher.sessions import norm
from claude_launcher.settings import SettingsScreen

REAL_AUTH_STATUS, REAL_AUTH_LOGOUT = terminal.auth_status, terminal.auth_logout  # conftest replaces them


@pytest.fixture
def cfg_file(tmp_path):
    f = tmp_path / "config.toml"
    ensure_config(f, str(tmp_path / "one"))
    return f


def comments(text):
    return [line for line in text.splitlines() if line.startswith("#")]


def test_adding_a_folder_keeps_comments_and_a_backup(tmp_path, cfg_file):
    before = cfg_file.read_text(encoding="utf-8")
    cfg = edit_config(cfg_file, partial(add_root, path=str(tmp_path / "it's")))
    assert cfg.roots == [str(tmp_path / "one"), str(tmp_path / "it's")] == load_config(cfg_file).roots
    assert comments(cfg_file.read_text(encoding="utf-8")) == comments(before)
    assert (tmp_path / "config.toml.bak").read_text(encoding="utf-8") == before
    with pytest.raises(ValueError, match="Already"):
        edit_config(cfg_file, partial(add_root, path=str(tmp_path / "one")))


def test_removing_the_first_root_keeps_folder_settings(tmp_path, cfg_file):
    with cfg_file.open("a", encoding="utf-8") as fh:
        fh.write("\n[folders.'sub/repo']\nclaude_args = ['-x']  # why\n")
    edit_config(cfg_file, partial(add_root, path=str(tmp_path / "two")))
    cfg = edit_config(cfg_file, partial(remove_root, path=str(tmp_path / "one")))
    assert cfg.roots == [str(tmp_path / "two")]
    assert cfg.folder_args(str(tmp_path / "one" / "sub" / "repo")) == ["-x"]
    assert "# why" in cfg_file.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="At least one"):
        edit_config(cfg_file, partial(remove_root, path=str(tmp_path / "two")))


def test_first_account_added_keeps_the_normal_one(cfg_file):
    cfg = edit_config(cfg_file, partial(add_account, name="work", config_dir="~/.claude-work"))
    assert list(cfg.accounts) == ["personal", "work"] and cfg.default_account == "personal"
    assert cfg.config_dir("personal") == ""
    assert cfg.config_dir("work") == os.path.normpath(os.path.expanduser("~/.claude-work"))


def test_accounts_change_and_invalid_changes_are_not_written(tmp_path, cfg_file):
    with cfg_file.open("a", encoding="utf-8") as fh:  # sections out of order
        fh.write("\n[accounts.a]\n[folders.x]\naccount = 'b'\n[accounts.b]\nconfig_dir = '~/.b'\n")
    cfg = edit_config(cfg_file, partial(add_account, name="c", config_dir="~/.c"))
    assert sorted(cfg.accounts) == ["a", "b", "c"]
    assert edit_config(cfg_file, partial(set_default_account, name="b")).default_account == "b"
    good = cfg_file.read_bytes()
    for name, folder in (("B", "~/.d"), ("d", "~/.b"), ("d/e", "~/.d"), ("d", "relative")):
        with pytest.raises(ValueError):
            edit_config(cfg_file, partial(add_account, name=name, config_dir=folder))
    assert cfg_file.read_bytes() == good
    cfg = edit_config(cfg_file, partial(remove_account, name="b"))
    assert sorted(cfg.accounts) == ["a", "c"] and cfg.default_account == "a"
    assert cfg.folder_account(str(tmp_path / "one" / "x")) == "a"


def test_rename_account(tmp_path, cfg_file):
    with cfg_file.open("a", encoding="utf-8") as fh:
        fh.write(
            "\n[accounts.a]\n\n[accounts.b]\nconfig_dir = '~/.b'  # why\n\n[accounts.c]\nconfig_dir = '~/.c'\n"
            "\n[folders.x]\naccount = 'b'\n"
        )
    cfg = edit_config(cfg_file, partial(rename_account, old="b", new="KU Leuven's lab (é)"))
    assert list(cfg.accounts) == ["a", "KU Leuven's lab (é)", "c"] and cfg.default_account == "a"
    assert cfg.config_dir("KU Leuven's lab (é)") == os.path.normpath(os.path.expanduser("~/.b"))
    assert cfg.folder_account(str(tmp_path / "one" / "x")) == "KU Leuven's lab (é)"
    assert "# why" in cfg_file.read_text(encoding="utf-8")
    cfg = edit_config(cfg_file, partial(rename_account, old="a", new="Home"))  # the default, and the first
    assert list(cfg.accounts) == ["Home", "KU Leuven's lab (é)", "c"] and cfg.default_account == "Home"
    assert next(iter(edit_config(cfg_file, partial(rename_account, old="Home", new="home")).accounts)) == "home"
    good = cfg_file.read_bytes()
    for new in ("C", "a/b", "dot.", " x", ""):
        with pytest.raises(ValueError):
            edit_config(cfg_file, partial(rename_account, old="home", new=new))
    assert cfg_file.read_bytes() == good


def test_rename_with_sections_out_of_order(cfg_file):
    with cfg_file.open("a", encoding="utf-8") as fh:
        fh.write("\n[accounts.a]\n[folders.x]\naccount = 'b'\n[accounts.b]\nconfig_dir = '~/.b'\n")
    cfg = edit_config(cfg_file, partial(rename_account, old="a", new="Home"))
    assert set(cfg.accounts) == {"Home", "b"} and cfg.default_account == "Home"


def test_rename_the_only_account(cfg_file):
    cfg = edit_config(cfg_file, partial(rename_account, old="personal", new="My own"))
    assert list(cfg.accounts) == ["My own"] and cfg.default_account == "My own" and cfg.config_dir("My own") == ""


def test_auth_status_asks_the_right_account(tmp_path, monkeypatch):
    asked = []

    def fake(args, env, **kw):
        asked.append(env.get("CLAUDE_CONFIG_DIR"))
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"loggedIn": True, "email": "me@example.com"}))

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "inherited")
    monkeypatch.setattr(terminal.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(terminal.subprocess, "run", fake)
    assert REAL_AUTH_STATUS(str(tmp_path)) == (True, "me@example.com")
    REAL_AUTH_STATUS("")
    REAL_AUTH_STATUS(None)
    assert asked == [str(tmp_path), None, "inherited"]
    assert REAL_AUTH_STATUS(str(tmp_path / "missing")) == (False, "not logged in")
    assert len(asked) == 3  # claude would create the folder


def test_logout_uses_the_right_account(tmp_path, monkeypatch):
    calls = []

    def fake(args, env, **kw):
        calls.append((args[1:], env.get("CLAUDE_CONFIG_DIR")))
        return subprocess.CompletedProcess(args, len(calls) - 1, stdout="", stderr="went wrong\n")

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "inherited")
    monkeypatch.setattr(terminal.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(terminal.subprocess, "run", fake)
    assert REAL_AUTH_LOGOUT(str(tmp_path)) == ""
    assert REAL_AUTH_LOGOUT("") == "went wrong"
    assert calls == [(["auth", "logout"], str(tmp_path)), (["auth", "logout"], None)]


def test_panel(ws, monkeypatch):
    """Add a folder and an account, log in to it, then remove both; the tree follows."""
    cfg_file = ws.tmp / "config.toml"
    ensure_config(cfg_file, str(ws.root))
    extra, work_dir = ws.tmp / "extra", ws.tmp / "work"
    extra.mkdir()
    ws.session(ws.path("alpha"), ID1, title="Home thing")
    write_session(work_dir / "projects", ws.path("alpha"), ID2, title="Office thing")
    monkeypatch.setattr("claude_launcher.config.DEFAULT_CONFIG_DIR", ws.tmp)  # its "projects" is ws.projects
    tabs, logged_in = [], set()
    monkeypatch.setattr(terminal, "open_tab", lambda *args: tabs.append(args))
    monkeypatch.setattr(
        terminal, "auth_status", lambda d: (True, "me@example.com") if d in logged_in else (False, "not logged in")
    )
    app = Launcher(ws.model(), config_file=cfg_file)
    notes: list[str] = []
    app.notify = lambda message, **k: notes.append(str(message))

    async def press(pilot, button):
        app.screen.query_one(button).focus()
        await pilot.press("enter")
        await pilot.pause(0.1)

    async def settle(pilot):
        await pilot.pause(0.1)
        await app.workers.wait_for_complete()
        await pilot.pause(0.1)

    async def script(app, pilot):
        await pilot.press("s")
        await pilot.pause(0.1)
        panel = app.screen
        assert isinstance(panel, SettingsScreen)

        await press(pilot, "#add-root")
        app.screen.query_one("Input").value = str(extra)
        await pilot.press("enter")
        await settle(pilot)
        assert app.model.cfg.roots == [str(ws.root), str(extra)]
        assert "r:" + norm(str(extra)) in app.nodes
        assert not app.model.cfg.accounts  # only what was changed

        await press(pilot, "#add-account")
        await pilot.press(*"work")
        app.screen.query_one("#config-dir").value = str(work_dir)
        await pilot.press("enter")
        await settle(pilot)
        sessions = app.model.index.sessions
        assert (sessions[ID1].account, sessions[ID2].account) == ("personal", "work")

        await pilot.press("enter")  # Log in is focused, with the new account selected
        await pilot.pause(0.1)
        assert tabs[0][2] == ["auth", "login"] and tabs[0][4] == str(work_dir)
        logged_in.add(str(work_dir))
        panel.check_logins()
        await settle(pilot)
        assert notes[-1] == "work: logged in as me@example.com"
        assert "me@example.com" in str(panel.query_one("#accounts").get_option_at_index(1).prompt)

        monkeypatch.setattr(terminal, "auth_logout", lambda d: logged_in.discard(d) or "")
        await press(pilot, "#logout")
        await pilot.press("escape")  # changed my mind
        await settle(pilot)
        assert logged_in
        await press(pilot, "#logout")
        await pilot.press("y")
        await settle(pilot)
        assert not logged_in and notes[-1] == "Logged out of work."
        assert "not logged in" in str(panel.query_one("#accounts").get_option_at_index(1).prompt)
        await press(pilot, "#logout")
        assert app.screen is panel and notes[-1] == "work is not logged in."

        await press(pilot, "#rename-account")
        app.screen.query_one("Input").value = "The lab"
        await pilot.press("enter")
        await settle(pilot)
        assert app.model.index.sessions[ID2].account == "The lab"
        assert "The lab" in str(panel.query_one("#accounts").get_option_at_index(1).prompt)

        await press(pilot, "#remove-account")
        await pilot.press("y")
        await settle(pilot)
        assert set(app.model.index.sessions) == {ID1}
        panel.query_one("#roots").highlighted = 1
        await press(pilot, "#remove-root")
        await pilot.press("y")
        await settle(pilot)
        assert app.model.cfg.roots == [str(ws.root)]
        await pilot.press("escape")
        await pilot.pause(0.1)
        assert not isinstance(app.screen, SettingsScreen)

    run(app, script)
