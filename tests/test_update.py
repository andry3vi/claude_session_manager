# SPDX-License-Identifier: GPL-3.0-or-later
"""Checking for a new release and installing it (GitHub is never contacted: conftest blocks fetch)."""

from __future__ import annotations

import hashlib
import time

import pytest
from test_app import make_app, run

from claude_launcher import update
from claude_launcher.update import Release

NEW = Release("99.0.0", "Better things")


def serve(monkeypatch, files: dict[str, bytes]):
    monkeypatch.setattr(update, "fetch", lambda url, timeout=0: files[url.rsplit("/", 1)[1]])


CHANGELOG = """# Changelog

## [1.10.0] - 2027-01-02

### Added
- Second.

## [1.9.0] - 2027-01-01

- First.

## [1.0.0] - 2026-01-01

- Known.

[1.10.0]: https://example.com
"""


def test_latest_release(monkeypatch):
    monkeypatch.setattr(update, "__version__", "1.0.0")
    monkeypatch.setattr(update, "final_url", lambda url: url.replace("latest", "tag/v1.10.0"))
    serve(monkeypatch, {"CHANGELOG.md": CHANGELOG.encode()})
    assert update.latest_release() == Release("1.10.0", "1.10.0\n### Added\n- Second.\n\n1.9.0\n- First.")
    monkeypatch.setattr(update, "__version__", "1.9.0")
    assert update.latest_release().notes == "### Added\n- Second."

    def offline(url, timeout=0):
        raise OSError

    monkeypatch.setattr(update, "fetch", offline)
    assert update.latest_release() == Release("1.10.0")  # the notes are optional
    for url in ("https://github.com/x/releases", "https://github.com/x/releases/tag/nightly"):
        monkeypatch.setattr(update, "final_url", lambda _, url=url: url)
        with pytest.raises(ValueError):
            update.latest_release()


def test_versions_compare_as_numbers(monkeypatch):
    monkeypatch.setattr(update, "__version__", "0.9.0")
    assert update.is_newer("0.10.0")
    assert not update.is_newer("0.9.0") and not update.is_newer("0.8.9")


@pytest.fixture
def exe(tmp_path):
    f = tmp_path / "claude-launcher.exe"
    f.write_bytes(b"old")
    return f


def good_files(data=b"new"):
    sums = f"{'0' * 64}  other.whl\n{hashlib.sha256(data).hexdigest()}  {update.EXE}\n"
    return {update.EXE: data, update.SUMS: sums.encode()}


def test_install_replaces_the_exe(monkeypatch, exe):
    serve(monkeypatch, good_files())
    monkeypatch.setattr(update, "reported_version", lambda f: "claude-launcher 99.0.0")
    update.install_release(NEW, exe)
    assert exe.read_bytes() == b"new"
    (old,) = exe.parent.glob("*.old.exe")
    assert old.read_bytes() == b"old"
    update.remove_leftovers(exe)
    assert [f.name for f in exe.parent.iterdir()] == [exe.name]


@pytest.mark.parametrize("problem", ["checksum", "no checksum", "does not start", "rename"])
def test_a_failed_install_keeps_the_old_version(monkeypatch, exe, problem):
    files = good_files()
    if problem == "checksum":
        files[update.EXE] = b"damaged"
    if problem == "no checksum":
        files[update.SUMS] = b""
    serve(monkeypatch, files)
    version = "" if problem == "does not start" else "claude-launcher 99.0.0"
    monkeypatch.setattr(update, "reported_version", lambda f: version)
    if problem == "rename":
        real = update.os.rename

        def rename(a, b):
            if str(a).endswith(".new.exe"):
                raise PermissionError("blocked")
            real(a, b)

        monkeypatch.setattr(update.os, "rename", rename)
    with pytest.raises((ValueError, OSError)):
        update.install_release(NEW, exe)
    assert exe.read_bytes() == b"old"
    assert [f.name for f in exe.parent.iterdir()] == [exe.name]


def app_with_update(ws, monkeypatch, release=NEW):
    installed = []
    monkeypatch.setattr(update, "can_install", lambda: True)
    monkeypatch.setattr(update, "latest_release", lambda: release)
    monkeypatch.setattr(update, "install_release", installed.append)
    app, notes = make_app(ws)
    app.dry_run = False
    return app, notes, installed


async def settle(app, pilot):
    await pilot.pause(0.1)
    await app.workers.wait_for_complete()
    await pilot.pause(0.1)


def test_update_and_restart(ws, monkeypatch):
    app, _, installed = app_with_update(ws, monkeypatch)

    async def script(app, pilot):
        await settle(app, pilot)
        assert app.screen.focused.id == "later"  # an Enter meant for the tree doesn't start the update
        assert "Better things" in str(app.screen.query_one("#notes").render())
        await pilot.click("#update")
        await settle(app, pilot)
        assert installed == [NEW]
        await pilot.press("y")
        await pilot.pause(0.1)

    run(app, script)
    assert app.return_value == "restart"


def test_later_and_skip(ws, monkeypatch):
    app, _, installed = app_with_update(ws, monkeypatch)

    async def later(app, pilot):
        await settle(app, pilot)
        await pilot.press("enter")
        await pilot.pause(0.1)
        assert len(app.screen_stack) == 1
        assert time.time() - app.model.state.update_checked < 60  # not asked again today
        app.check_updates()
        await settle(app, pilot)
        await pilot.click("#skip")
        await pilot.pause(0.1)
        app.check_updates()
        await settle(app, pilot)
        assert len(app.screen_stack) == 1  # skipped
        app.action_check_updates()
        await settle(app, pilot)
        assert len(app.screen_stack) == 2  # asked for explicitly

    run(app, later)
    assert installed == []


def test_no_check_when_not_wanted(ws, monkeypatch):
    for change in ("config", "recent", "source"):
        app, _, _ = app_with_update(ws, monkeypatch)
        if change == "config":
            app.model.cfg.check_updates = False
        elif change == "recent":
            app.model.state.update_checked = time.time()
        else:
            monkeypatch.setattr(update, "can_install", lambda: False)

        async def script(app, pilot):
            await settle(app, pilot)
            assert len(app.screen_stack) == 1

        run(app, script)


def test_problems_are_silent_unless_asked(ws, monkeypatch):
    app, notes, _ = app_with_update(ws, monkeypatch)

    def offline():
        raise OSError("no network")

    monkeypatch.setattr(update, "latest_release", offline)

    async def script(app, pilot):
        await settle(app, pilot)
        assert not [n for n in notes if "no network" in n]
        app.action_check_updates()
        await settle(app, pilot)
        assert "no network" in notes[-1]
        monkeypatch.setattr(update, "latest_release", lambda: Release(update.__version__))
        app.action_check_updates()
        await settle(app, pilot)
        assert "latest version" in notes[-1]

    run(app, script)
