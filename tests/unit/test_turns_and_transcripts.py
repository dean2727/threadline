from __future__ import annotations

import json
from datetime import timedelta

from tests.conftest import T0, make_repo, t_prompt, t_stop, t_tool_result, write_transcript
from threadline.adapters.claude_code import transcripts
from threadline.adapters.claude_code.turns import align

S = timedelta(seconds=1)


def test_equal_counts_match_by_order():
    assert align([T0 + 100 * S, T0], [(0, T0 + 50 * S), (1, T0 + 500 * S)]) == [1, 0]


def test_missing_live_stops_get_fresh_indices():
    assert align([T0, T0 + 61 * S, T0 + 120 * S], [(0, T0 + 60 * S)]) == [1, 0, 2]


def test_nothing_known_numbers_from_zero():
    assert align([T0, T0 + S], []) == [0, 1]


def test_parse_keeps_your_prompts_and_attributes_stops(tmp_path):
    repo = make_repo(tmp_path, "a")
    entries = [
        t_prompt("p1", T0, repo, text="first"),
        t_tool_result("p1", T0 + S, repo),
        {**t_prompt("meta", T0 + 2 * S, repo), "isMeta": True},
        {**t_prompt("sys", T0 + 2 * S, repo), "promptSource": "system"},
        {**t_prompt("forked", T0 + 2 * S, repo), "forkedFrom": {"sessionId": "x", "messageUuid": "y"}},
        {**t_prompt("side", T0 + 2 * S, repo), "isSidechain": True},
        t_stop(T0 + 3 * S, repo),
        t_prompt("p2", T0 + 4 * S, repo, text="second"),
        t_stop(T0 + 5 * S, repo),
        t_stop(T0 + 6 * S, repo),
    ]
    path = write_transcript(tmp_path / "projects", "proj", "s1", entries)
    with path.open("a") as fh:
        fh.write("{not json\n")
    t = transcripts.parse(path)
    assert [p.prompt_id for p in t.prompts] == ["p1", "p2"]
    # A stop belongs to the prompt being processed, including a system-initiated
    # turn ("sys"), which is not one of your prompts. Copies and side chains don't count.
    assert [s.prompt_id for s in t.stops] == ["sys", "p2", "p2"]
    assert t.skipped_lines == 1


def test_session_files_skip_subagent_transcripts(tmp_path):
    projects = tmp_path / "projects"
    top = write_transcript(projects, "proj", "s1", [])
    nested = projects / "proj" / "s1" / "subagents"
    nested.mkdir(parents=True)
    (nested / "agent.jsonl").write_text(json.dumps({}) + "\n")
    assert transcripts.session_files(projects) == [top]
