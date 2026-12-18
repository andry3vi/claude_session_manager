# SPDX-License-Identifier: GPL-3.0-or-later
"""Small modal dialogs: one line of text, and yes/no."""

from __future__ import annotations

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Label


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
