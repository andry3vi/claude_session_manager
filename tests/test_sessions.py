# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import json
import os

import pytest
from conftest import ID1, ID2, dump

from claude_launcher import sessions
from claude_launcher.sessions import MOVED_MARKER, move_session, project_dir_for, read_session, repo_folder


def test_project_dir_name_matches_claude_code(tmp_path):
    d = project_dir_for(r"C:\Users\me\Documents\my_repo", tmp_path)
    assert d.name == "C--Users-me-Documents-my-repo"


def test_reads_titles_prompts_and_flags(ws):
    f = ws.session(ws.path("alpha"), ID1, title="Mine", ai_title="Auto", prompts=("first", "second"), remote=True)
    s = read_session(f, f.stat().st_size, f.stat().st_mtime)
    assert s.title == "Mine"
    assert s.ai_title == "Auto"
    assert s.first_prompt == "first"  # skips commands and meta messages
    assert s.last_prompt == "second"
    assert s.remote
    assert s.branch == "main"
    assert s.cwd == ws.path("alpha")


def test_title_falls_back_to_prompt_then_id(ws):
    f = ws.session(ws.path("alpha"), ID1, prompts=("explain the build",))
    assert read_session(f, f.stat().st_size, 0).title == "explain the build"
    f = ws.session(ws.path("alpha"), ID2, prompts=())
    s = read_session(f, f.stat().st_size, 0)
    assert s.title == ID2[:8]
    assert not s.has_prompt


def test_tool_results_are_not_prompts(ws):
    d = project_dir_for(ws.path("alpha"), ws.projects)
    d.mkdir(parents=True)
    f = d / f"{ID1}.jsonl"
    content = [{"type": "tool_result", "content": "x"}]
    f.write_text(dump({"type": "user", "message": {"content": content}, "cwd": ws.path("alpha")}) + "\n")
    assert read_session(f, f.stat().st_size, 0).first_prompt is None


def test_title_in_the_middle_of_a_big_file(ws, monkeypatch):
    monkeypatch.setattr(sessions, "HEAD_BYTES", 1024)
    monkeypatch.setattr(sessions, "TAIL_BYTES", 1024)
    d = project_dir_for(ws.path("alpha"), ws.projects)
    d.mkdir(parents=True)
    f = d / f"{ID1}.jsonl"
    filler = dump({"type": "assistant", "cwd": ws.path("alpha"), "pad": "x" * 200})
    middle = dump({"type": "custom-title", "customTitle": "Hidden away"})
    f.write_text("\n".join([filler] * 20 + [middle] + [filler] * 20) + "\n")
    assert read_session(f, f.stat().st_size, 0).custom_title == "Hidden away"


def test_worktree_sessions_belong_to_their_repo():
    assert repo_folder(r"C:\r\alpha\.claude\worktrees\fix-1") == r"C:\r\alpha"
    assert repo_folder(r"C:\r\alpha") == r"C:\r\alpha"


def test_index_uses_cache_and_sees_changes(ws):
    f = ws.session(ws.path("alpha"), ID1, title="One")
    ix = ws.index()
    assert ix.sessions[ID1].title == "One"
    assert ix.refresh() is False  # nothing changed
    ws.session(ws.path("alpha"), ID1, title="Renamed", mtime=f.stat().st_mtime + 10)
    assert ix.refresh() is True
    assert ix.sessions[ID1].title == "Renamed"
    assert json.loads((ws.tmp / "cache" / "index.json").read_text())["files"]


def test_same_session_twice_keeps_the_fuller_copy(ws):
    ws.session(ws.path("alpha"), ID1, prompts=("a",))
    ws.session(ws.path("group", "beta"), ID1, prompts=("a", "b", "c"))
    assert ws.index().sessions[ID1].folder == ws.path("group", "beta")


def test_move_session(ws):
    old = ws.session(ws.path("group", "gone"), ID1, title="Moving")
    s = ws.index().sessions[ID1]
    new, renamed = move_session(s, ws.path("alpha"), ws.projects)

    assert renamed
    assert new.parent == project_dir_for(ws.path("alpha"), ws.projects)
    assert f'"cwd":{json.dumps(ws.path("alpha"))}' in new.read_text(encoding="utf-8")
    assert not old.exists()
    assert old.with_name(old.name + ".moved").exists()  # the original is kept
    assert old.with_name(old.name + MOVED_MARKER).read_text(encoding="utf-8") == ws.path("alpha")
    assert ws.index().sessions[ID1].folder == ws.path("alpha")


def test_leftovers_at_the_old_place_are_ignored(ws):
    old = ws.session(ws.path("group", "gone"), ID1, title="Moving")
    move_session(ws.index().sessions[ID1], ws.path("alpha"), ws.projects)
    # A session that was still running keeps writing to its old file
    old.write_text(dump({"type": "user", "cwd": ws.path("group", "gone"), "pad": "x" * 5000}) + "\n")
    ix = ws.index()
    assert ix.sessions[ID1].folder == ws.path("alpha")


def test_move_refuses_same_folder_and_existing_target(ws):
    ws.session(ws.path("alpha"), ID1)
    s = ws.index().sessions[ID1]
    with pytest.raises(ValueError):
        move_session(s, ws.path("alpha"), ws.projects)
    ws.session(ws.path("group", "beta"), ID1)
    s = ws.index().sessions[ID1]
    other = (
        ws.path("alpha")
        if os.path.normcase(s.folder) != os.path.normcase(ws.path("alpha"))
        else ws.path("group", "beta")
    )
    with pytest.raises(FileExistsError):
        move_session(s, other, ws.projects)


def test_rename_appends_a_title_that_wins(ws):
    from claude_launcher.sessions import rename_session

    f = ws.session(ws.path("alpha"), ID1, title="Old name")
    f.write_bytes(f.read_bytes().rstrip(b"\n"))  # also when the last line has no newline
    rename_session(ws.index().sessions[ID1], "New ‘name’")
    s = ws.index().sessions[ID1]
    assert s.custom_title == "New ‘name’" and s.first_prompt == "hello"
    assert all(json.loads(line) for line in f.read_text(encoding="utf-8").splitlines())


def test_delete_moves_the_transcript_to_the_trash(ws):
    from claude_launcher.sessions import delete_session

    f = ws.session(ws.path("alpha"), ID1)
    (f.parent / ID1 / "subagents").mkdir(parents=True)
    trash = ws.tmp / "trash"
    dst = delete_session(ws.index().sessions[ID1], trash)
    assert dst == trash / f.parent.name / f.name and dst.exists()
    assert (trash / f.parent.name / ID1 / "subagents").is_dir()
    assert not f.exists() and not (f.parent / ID1).exists()
    assert ID1 not in ws.index().sessions
