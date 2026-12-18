# SPDX-License-Identifier: GPL-3.0-or-later
"""Small modal dialogs: one line of text, and yes/no."""

from __future__ import annotations

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Static

from claude_launcher import __version__
from claude_launcher.update import Release


class InputScreen(ModalScreen[str | None]):
    """Asks for one line of text; Esc cancels."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, message: Text | str, placeholder: str = "", value: str = "", hint: str = "") -> None:
        super().__init__()
        self.message, self.placeholder, self.value, self.hint = message, placeholder, value, hint

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.message)
            yield Input(value=self.value, placeholder=self.placeholder)
            yield Label(self.hint or "Enter: ok   Esc: cancel", classes="hint")

    @on(Input.Submitted)
    def submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS = [
        Binding("y", "answer(True)", "Yes"),
        Binding("enter", "answer(True)", "Yes"),
        Binding("n", "answer(False)", "No"),
        Binding("escape", "answer(False)", "No"),
    ]

    def __init__(self, message: str) -> None:
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.message)
            yield Label("Enter/y: yes   Esc/n: no", classes="hint")

    def action_answer(self, value: bool) -> None:
        self.dismiss(value)


class UpdateScreen(ModalScreen[str]):
    """Offers a new release: 'update', 'skip' or 'later'."""

    CSS = """
    #notes-box { height: auto; max-height: 16; margin: 1 0; }
    UpdateScreen Horizontal { height: auto; }
    UpdateScreen Button { margin-right: 1; }
    """
    BINDINGS = [Binding("escape", "answer('later')", "Later")]

    def __init__(self, release: Release, can_install: bool, asked: bool) -> None:
        super().__init__()
        self.release, self.can_install, self.asked = release, can_install, asked

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(Text(f"Claude launcher {self.release.version} is available (this is {__version__})", "bold"))
            with VerticalScroll(id="notes-box"):
                yield Static(Text(self.release.notes or self.release.page), id="notes")
            if not self.can_install:
                yield Label("Installed with Python: update it with uv, or update.cmd in a clone of the repo.")
            with Horizontal():
                if self.can_install:
                    yield Button("Update", id="update", variant="primary")
                yield Button("Later", id="later")
                yield Button("Skip this version", id="skip")

    def on_mount(self) -> None:
        # When it appears by itself, an Enter meant for the list must not start the update
        self.query_one("#update" if self.asked and self.can_install else "#later", Button).focus()

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id)

    def action_answer(self, value: str) -> None:
        self.dismiss(value)
