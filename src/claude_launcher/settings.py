# SPDX-License-Identifier: GPL-3.0-or-later
"""The settings panel: folders shown as trees, and Claude accounts with their login."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from pathlib import Path

from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, OptionList
from tomlkit import TOMLDocument

from claude_launcher import __version__, terminal
from claude_launcher.config import (
    IMPLICIT_ACCOUNT,
    Account,
    Config,
    add_account,
    add_root,
    edit_config,
    remove_account,
    remove_root,
    rename_account,
    set_default_account,
)
from claude_launcher.dialogs import ConfirmScreen, InputScreen

LOGIN_WAIT = 600  # seconds to keep checking whether a login was completed


class AccountScreen(ModalScreen[tuple[str, str] | None]):
    """Asks for the name and the Claude Code folder of a new account."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(Text("Add an account", "bold"))
            yield Input(placeholder="Any name, e.g. University lab", id="name")
            yield Input(placeholder="Its Claude Code folder (empty: ~/.claude-<name>)", id="config-dir")
            yield Label("Enter: add   Tab: next field   Esc: cancel", classes="hint")

    @on(Input.Submitted)
    def submitted(self) -> None:
        name = self.query_one("#name", Input).value.strip()
        if not name:
            self.query_one("#name", Input).focus()
            return
        folder = self.query_one("#config-dir", Input).value.strip().strip('"')
        self.dismiss((name, folder or "~/.claude-" + re.sub(r"[^\w-]+", "-", name).strip("-")))

    def action_cancel(self) -> None:
        self.dismiss(None)


class SettingsScreen(ModalScreen[None]):
    """Every change is saved to config.toml at once and passed to on_change."""

    CSS = """
    #settings { width: 110; max-width: 95%; height: auto; max-height: 95%;
                border: thick $primary; background: $surface; padding: 1 2; }
    #settings OptionList { height: auto; min-height: 3; max-height: 10; }
    #settings Horizontal { height: auto; margin-bottom: 1; }
    #version { margin: 1; color: $text-muted; }
    #settings Button { margin-right: 1; min-width: 10; }
    """
    BINDINGS = [Binding("escape", "close", "Close")]

    def __init__(self, cfg: Config, path: Path, on_change: Callable[[Config], None], dry_run: bool = False) -> None:
        super().__init__()
        self.cfg, self.path, self.on_change, self.dry_run = cfg, path, on_change, dry_run
        self.status: dict[str, tuple[bool, str]] = {}  # account -> logged in, as whom
        self.checking: set[str] = set()
        self.logins: dict[str, float] = {}  # account -> when its login was opened

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="settings", can_focus=False):
            yield Label(Text("Folders shown as trees", "bold"))
            yield OptionList(id="roots")
            with Horizontal():
                yield Button("Add folder", id="add-root")
                yield Button("Remove", id="remove-root")
            yield Label(Text("Claude accounts", "bold"))
            yield OptionList(id="accounts")
            with Horizontal():
                yield Button("Log in", id="login", variant="primary")
                yield Button("Log out", id="logout")
                yield Button("Add account", id="add-account")
                yield Button("Rename", id="rename-account")
                yield Button("Make default", id="default-account")
                yield Button("Remove", id="remove-account")
            with Horizontal():
                yield Button("Check for updates", action="app.check_updates")
                yield Label(f"Version {__version__}", id="version")
            yield Label("Tab: next   ↑ ↓: choose   Enter: press the button   Esc: close", classes="hint")

    def on_mount(self) -> None:
        self.show()
        for a in self.accounts:
            self.check(a.name)
        self.set_interval(3, self.check_logins)

    def action_close(self) -> None:
        self.dismiss(None)

    # Contents ----------------------------------------------------------------
    @property
    def accounts(self) -> list[Account]:
        return list(self.cfg.accounts.values()) or [Account(IMPLICIT_ACCOUNT)]

    def show(self) -> None:
        self.fill("#roots", [Text(r, "" if os.path.isdir(r) else "red") for r in self.cfg.roots])
        default = self.cfg.default_account or IMPLICIT_ACCOUNT
        self.fill("#accounts", [self.account_text(a, a.name == default) for a in self.accounts])

    def fill(self, selector: str, rows: list[Text]) -> None:
        option_list = self.query_one(selector, OptionList)
        at = option_list.highlighted or 0
        option_list.clear_options()
        option_list.add_options(rows)
        option_list.highlighted = min(at, len(rows) - 1)

    def account_text(self, a: Account, default: bool) -> Text:
        t = Text(no_wrap=True, overflow="ellipsis")
        t.append(a.name.ljust(max(len(x.name) for x in self.accounts) + 2), "bold")
        logged_in, who = self.status.get(a.name, (False, "checking…"))
        t.append(who, "green" if logged_in else "yellow")
        if default:
            t.append("  default", "cyan")
        t.append(f"  {a.config_dir or '~/.claude'}", "dim")
        return t

    def selected_account(self) -> Account:
        return self.accounts[self.query_one("#accounts", OptionList).highlighted or 0]

    def change(self, edit: Callable[[TOMLDocument], None]) -> bool:
        try:
            self.cfg = edit_config(self.path, edit)
        except (OSError, ValueError) as e:
            self.app.notify(f"Not saved: {e}", severity="error", markup=False)
            return False
        self.show()
        self.on_change(self.cfg)
        return True

    # Login status ------------------------------------------------------------
    def check(self, name: str) -> None:
        if name not in self.checking:
            self.checking.add(name)
            self.check_worker(name, self.cfg.config_dir(name))

    @work(thread=True, group="auth")
    def check_worker(self, name: str, config_dir: str | None) -> None:
        result = terminal.auth_status(config_dir)
        self.app.call_from_thread(self.checked, name, result)

    def checked(self, name: str, result: tuple[bool, str]) -> None:
        self.checking.discard(name)
        if not self.is_attached or self.status.get(name) == result:
            return
        self.status[name] = result
        if name in self.logins and result[0]:
            del self.logins[name]
            self.app.notify(f"{name}: logged in as {result[1]}", markup=False)
        self.show()

    def check_logins(self) -> None:
        names = [a.name for a in self.accounts]
        for name, started in list(self.logins.items()):
            if name not in names or time.monotonic() - started > LOGIN_WAIT:
                del self.logins[name]
            else:
                self.check(name)

    # Buttons -----------------------------------------------------------------
    @on(Button.Pressed, "#add-root")
    def add_root_pressed(self) -> None:
        def add(answer: str | None) -> None:
            if not answer:
                return
            path = self.cfg.resolve(answer)
            if not os.path.isdir(path):
                self.app.notify(f"Not a folder: {path}", severity="error", markup=False)
                return
            self.change(lambda doc: add_root(doc, path))

        message = Text("Folder to show (git repos inside it are found automatically)", "bold")
        self.app.push_screen(InputScreen(message, r"C:\path\to\folder", hint="Enter: add   Esc: cancel"), add)

    @on(Button.Pressed, "#remove-root")
    def remove_root_pressed(self) -> None:
        path = self.cfg.roots[self.query_one("#roots", OptionList).highlighted or 0]

        def remove(yes: bool | None) -> None:
            if yes:
                self.change(lambda doc: remove_root(doc, path))

        message = f"Stop showing {path}?\nNothing is deleted. Its sessions move to 'Other locations'."
        self.app.push_screen(ConfirmScreen(message), remove)

    @on(Button.Pressed, "#add-account")
    def add_account_pressed(self) -> None:
        def add(answer: tuple[str, str] | None) -> None:
            if answer and self.change(lambda doc: add_account(doc, *answer)):
                name = answer[0]
                self.status.pop(name, None)
                self.query_one("#accounts", OptionList).highlighted = [a.name for a in self.accounts].index(name)
                self.check(name)
                self.app.notify(f"Added {name}. Press Log in to sign in to it.", markup=False)
                self.query_one("#login", Button).focus()

        self.app.push_screen(AccountScreen(), add)

    @on(Button.Pressed, "#rename-account")
    def rename_account_pressed(self) -> None:
        old = self.selected_account().name

        def rename(new: str | None) -> None:
            if not new or new == old or not self.change(lambda doc: rename_account(doc, old, new)):
                return
            if old in self.logins:
                self.logins[new] = self.logins.pop(old)
            if old in self.status:
                self.status[new] = self.status.pop(old)
                self.show()
            self.check(new)

        message = Text.assemble(("Rename the account\n", "bold"), ("Its folder and login stay the same.", "dim"))
        self.app.push_screen(InputScreen(message, "New name", old), rename)

    @on(Button.Pressed, "#remove-account")
    def remove_account_pressed(self) -> None:
        a = self.selected_account()

        def remove(yes: bool | None) -> None:
            if yes:
                self.change(lambda doc: remove_account(doc, a.name))

        message = (
            f"Stop using the account '{a.name}' here?\n"
            f"Its sessions are no longer listed; {a.config_dir or '~/.claude'} and its login are kept."
        )
        self.app.push_screen(ConfirmScreen(message), remove)

    @on(Button.Pressed, "#default-account")
    def default_account_pressed(self) -> None:
        name = self.selected_account().name
        self.change(lambda doc: set_default_account(doc, name))

    @on(Button.Pressed, "#logout")
    def logout_pressed(self) -> None:
        a = self.selected_account()
        logged_in, who = self.status.get(a.name, (True, ""))  # not known yet: let claude decide
        if not logged_in and who == "not logged in":
            self.app.notify(f"{a.name} is not logged in.", markup=False)
            return
        config_dir = self.cfg.config_dir(a.name)

        def logout(yes: bool | None) -> None:
            if not yes:
                return
            if self.dry_run:
                command = terminal.claude_command(["auth", "logout"], config_dir)
                self.app.notify(f"[dry run] {command}", markup=False)
                return
            self.logins.pop(a.name, None)
            self.logout_worker(a.name, config_dir)

        message = (
            f"Log out of '{a.name}'{f' ({who})' if who else ''}?\n"
            "Its sessions are kept, but need a new login to continue, also those open now."
        )
        self.app.push_screen(ConfirmScreen(message), logout)

    @work(thread=True, group="auth")
    def logout_worker(self, name: str, config_dir: str | None) -> None:
        error = terminal.auth_logout(config_dir)
        status = terminal.auth_status(config_dir)
        message = f"Couldn't log out of {name}: {error}" if error else f"Logged out of {name}."
        severity = "error" if error else "information"
        self.app.call_from_thread(self.app.notify, message, severity=severity, markup=False)
        self.app.call_from_thread(self.checked, name, status)

    @on(Button.Pressed, "#login")
    def login_pressed(self) -> None:
        a = self.selected_account()
        config_dir = self.cfg.config_dir(a.name)
        args = ["auth", "login"]
        if self.dry_run:
            self.app.notify(f"[dry run] {terminal.claude_command(args, config_dir)}", markup=False)
            return
        terminal.open_tab(str(Path.home()), f"Log in: {a.name}", args, self.cfg.window, config_dir)
        self.status.pop(a.name, None)  # so that logging in again as the same user is noticed too
        self.logins[a.name] = time.monotonic()
        self.app.notify(
            f"Finish the login for '{a.name}' in the new tab and the browser.\n"
            "Check that the browser is signed in to the right account.",
            markup=False,
            timeout=10,
        )
