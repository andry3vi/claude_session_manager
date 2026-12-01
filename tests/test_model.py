# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import os
import shutil
import time
from datetime import datetime

from conftest import ID1, ID2, ID3, ID4

from claude_launcher.model import age, format_view
from claude_launcher.sessions import norm


def names(folders):
    return [f.name for f in folders]


def test_tree_has_repos_sessions_other_and_missing(ws):
    ws.session(ws.path("alpha"), ID1, title="In alpha")
    ws.session(ws.path("group", "gone"), ID2, title="Lost")
    outside = ws.tmp / "elsewhere"
    outside.mkdir()
    ws.session(str(outside), ID3, title="Outside")

    view = ws.model().build()
    root = view.roots[0]
    assert names(root.sorted_children()) == ["alpha", "group"]
    alpha = root.children["alpha"]
    assert alpha.is_repo and [s.title for s in alpha.sessions] == ["In alpha"]
    group = root.children["group"]
    assert names(group.sorted_children()) == ["beta"]  # gamma: no repo, no sessions
    assert [f.path for f in view.other] == [str(outside)]
    assert [f.path for f in view.missing] == [ws.path("group", "gone")]
    assert root.total() == 1


def test_sessions_newest_first(ws):
    now = time.time()
    ws.session(ws.path("alpha"), ID1, title="old", mtime=now - 100)
    ws.session(ws.path("alpha"), ID2, title="new", mtime=now)
    alpha = ws.model().build().roots[0].children["alpha"]
    assert [s.title for s in alpha.sessions] == ["new", "old"]


def test_search(ws):
    ws.session(ws.path("alpha"), ID1, title="Waveguide design", prompts=("tune the cavity",))
    ws.session(ws.path("alpha"), ID2, title="Other thing")
    m = ws.model()
    alpha = m.build("cavity").roots[0].children["alpha"]
    assert [s.id for s in alpha.sessions] == [ID1]
    assert "group" not in m.build("cavity").roots[0].children
    # a folder name match shows all its sessions
    assert len(m.build("alpha").roots[0].children["alpha"].sessions) == 2


def test_hidden_and_empty_sessions(ws):
    ws.session(ws.path("alpha"), ID1, title="Keep")
    ws.session(ws.path("alpha"), ID2, title="Hide me")
    ws.session(ws.path("alpha"), ID3, prompts=())
    m = ws.model()
    m.state.hidden_sessions.add(ID2)
    assert [s.id for s in m.build().roots[0].children["alpha"].sessions] == [ID1]
    assert len(m.build(show_hidden=True).roots[0].children["alpha"].sessions) == 3
    m.state.hidden_folders.add(norm(ws.path("group")))
    assert "group" not in m.build().roots[0].children
    assert m.build(show_hidden=True).roots[0].children["group"].hidden


def test_favourites(ws):
    now = time.time()
    ws.session(ws.path("alpha"), ID1, title="a1", mtime=now - 10)
    ws.session(ws.path("alpha"), ID2, title="a2", mtime=now)
    ws.session(ws.path("group", "beta"), ID3, title="b1")
    m = ws.model()
    m.state.fav_folders.add(norm(ws.path("alpha")))
    m.state.fav_sessions.add(ID3)
    view = m.build()
    assert names(view.fav_folders) == ["alpha"]
    assert [s.id for s in view.fav_sessions] == [ID3]
    # favourite folders open their latest session; running ones are skipped
    assert [s.id for s in m.favourite_targets({})] == [ID3, ID2]
    assert [s.id for s in m.favourite_targets({ID3: 1})] == [ID2]


def test_commands(ws):
    ws.session(ws.path("alpha"), ID1, title="My session")
    m = ws.model(claude_args=["--model", "opus"])
    m.cfg.folders[norm(ws.path("alpha"))] = {"claude_args": ["--add-dir", "x"]}
    s = m.index.sessions[ID1]
    workdir, args = m.resume_args(s)
    assert workdir == ws.path("alpha")
    assert args == ["--resume", ID1, "--remote-control", "pc - My session", "--model", "opus", "--add-dir", "x"]
    assert m.new_args(ws.path("alpha"), "", ID2)[:4] == ["--session-id", ID2, "--remote-control", "pc - alpha"]
    assert "-n" in m.new_args(ws.path("alpha"), "named", ID2)
    m.cfg.remote_control = False
    assert "--remote-control" not in m.resume_args(s)[1]


def test_worktree_session_resumes_in_its_worktree(ws):
    wt = os.path.join(ws.path("alpha"), ".claude", "worktrees", "fix")
    os.makedirs(wt)
    ws.session(wt, ID1, title="In a worktree")
    m = ws.model()
    s = m.index.sessions[ID1]
    assert s.folder == ws.path("alpha")
    assert m.resume_args(s)[0] == wt
    shutil.rmtree(wt)
    assert m.resume_args(s)[0] == ws.path("alpha")


def test_find_session(ws):
    now = time.time()
    ws.session(ws.path("alpha"), ID1, title="dup", mtime=now - 10)
    ws.session(ws.path("alpha"), ID2, title="dup", mtime=now)
    ws.session(ws.path("alpha"), ID4, ai_title="Auto named")
    m = ws.model()
    assert m.find_session(ID1).id == ID1
    assert m.find_session("4444").id == ID4
    assert m.find_session("dup").id == ID2  # newest
    assert m.find_session("auto named").id == ID4
    assert m.find_session("nothing") is None


def test_suggest_folder_after_a_reorganisation(ws):
    ws.session(ws.path("beta"), ID1, title="Was at top level")  # repos/beta no longer exists
    m = ws.model()
    assert m.suggest_folder(m.index.sessions[ID1]) == ws.path("group", "beta")


def test_pending_sessions_show_until_indexed(ws):
    from claude_launcher.sessions import Session

    m = ws.model()
    m.pending[ID1] = Session(id=ID1, file="", size=0, mtime=time.time(), cwd=ws.path("alpha"),
                             folder=ws.path("alpha"), extra={"pending": True})  # fmt: skip
    assert [s.id for s in m.build().roots[0].children["alpha"].sessions] == [ID1]
    ws.session(ws.path("alpha"), ID1, title="Now real")
    m.index.refresh()
    assert m.build().roots[0].children["alpha"].sessions[0].title == "Now real"
    assert not m.pending


def test_format_view(ws):
    ws.session(ws.path("alpha"), ID1, title="Listed", remote=True)
    text = format_view(ws.model().build(), {ID1: 42})
    assert "alpha/  (1)" in text
    assert "● Listed" in text and "rc" in text


def test_age():
    now = datetime(2026, 11, 27, 15, 0)
    assert age(datetime(2026, 11, 27, 9, 5).timestamp(), now) == "09:05"
    assert age(datetime(2026, 11, 24, 9, 5).timestamp(), now) == "Tue 09:05"
    assert age(datetime(2026, 3, 2).timestamp(), now) == "02 Mar"
    assert age(datetime(2025, 3, 2).timestamp(), now) == "2025-03-02"


def test_subfolders_lists_every_folder_but_skipped_and_hidden_ones(ws):
    for p in ("group/gamma/deep", "group/.hidden", "group/node_modules"):
        (ws.root / p).mkdir(parents=True)
    model = ws.model(skip=["node_modules"])
    found = model.subfolders(ws.path("group"))
    assert [(f.name, f.is_repo) for f in found] == [("beta", True), ("gamma", False)]
    model.state.hidden_folders.add(ws.path("group", "gamma"))
    assert [f.name for f in model.subfolders(ws.path("group"))] == ["beta"]
    assert [f.hidden for f in model.subfolders(ws.path("group"), show_hidden=True)] == [False, True]
