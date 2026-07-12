import json
from pathlib import Path

from src.core.skill_runner import ProviderResult, run_skill_evals
from src.core.skill_tool_asserts import (
    ToolCall,
    grade_tool_assertions,
    parse_tool_assertions,
    parse_tool_calls,
)


def make_call(name: str, arguments: dict) -> ToolCall:
    return ToolCall(
        name=name,
        arguments=json.dumps(arguments),
        parsed_arguments=arguments,
    )


def grade_one(assertion_dict: dict, calls):
    assertions = parse_tool_assertions([assertion_dict], "evals[0]")
    return grade_tool_assertions(calls, assertions)[0]


def test_tool_called_and_not_called():
    calls = [make_call("read_email_thread", {"id": "18f7"})]

    assert grade_one({"type": "tool-called", "name": "read_email_thread"}, calls).passed
    assert not grade_one({"type": "tool-called", "name": "search_email"}, calls).passed
    assert grade_one({"type": "tool-not-called", "name": "search_email"}, calls).passed
    result = grade_one({"type": "tool-not-called", "name": "read_email_thread"}, calls)
    assert not result.passed
    assert "1 time(s)" in result.evidence


def test_tool_arg_assertions_with_dot_and_index_paths():
    calls = [
        make_call(
            "run_command",
            {"input": {"command": "python scripts/extract.py"}, "files": ["a.csv"]},
        )
    ]

    assert grade_one(
        {
            "type": "tool-arg-equals",
            "name": "run_command",
            "path": "files[0]",
            "value": "a.csv",
        },
        calls,
    ).passed
    assert grade_one(
        {
            "type": "tool-arg-contains",
            "name": "run_command",
            "path": "input.command",
            "value": "extract.py",
        },
        calls,
    ).passed
    assert grade_one(
        {
            "type": "tool-arg-matches",
            "name": "run_command",
            "path": "input.command",
            "pattern": r"python\s+scripts/",
        },
        calls,
    ).passed
    failed = grade_one(
        {
            "type": "tool-arg-equals",
            "name": "run_command",
            "path": "files[0]",
            "value": "b.csv",
        },
        calls,
    )
    assert not failed.passed
    assert '"a.csv"' in failed.evidence


def test_tool_call_count_bounds():
    calls = [make_call("search", {}), make_call("search", {})]

    assert grade_one(
        {"type": "tool-call-count", "name": "search", "max": 2}, calls
    ).passed
    assert not grade_one(
        {"type": "tool-call-count", "name": "search", "max": 1}, calls
    ).passed
    assert grade_one({"type": "tool-call-count", "min": 1}, calls).passed


def test_invalid_regex_fails_with_evidence():
    calls = [make_call("run", {"cmd": "x"})]
    result = grade_one(
        {"type": "tool-arg-matches", "name": "run", "path": "cmd", "pattern": "["},
        calls,
    )
    assert not result.passed
    assert "invalid regex" in result.evidence


def test_parse_tool_calls_from_openai_payload():
    raw = [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "search", "arguments": '{"query": "revenue"}'},
        },
        {"type": "function", "function": {"name": "bad", "arguments": "not json"}},
        "garbage",
    ]

    calls = parse_tool_calls(raw)

    assert len(calls) == 2
    assert calls[0].name == "search"
    assert calls[0].parsed_arguments == {"query": "revenue"}
    assert calls[1].parsed_arguments is None


def write_tool_skill(root: Path) -> Path:
    skill_dir = root / "search-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: search-skill
description: Search before answering. Use when questions need fresh data.
---

# Search Skill

Always call the search tool before answering.
""",
        encoding="utf-8",
    )
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "search-skill",
                "evals": [
                    {
                        "id": "uses-search",
                        "prompt": "What is the latest revenue figure?",
                        "tools": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "search",
                                    "parameters": {
                                        "type": "object",
                                        "properties": {"query": {"type": "string"}},
                                    },
                                },
                            }
                        ],
                        "tool_assertions": [
                            {"type": "tool-called", "name": "search"},
                            {
                                "type": "tool-arg-contains",
                                "name": "search",
                                "path": "query",
                                "value": "revenue",
                            },
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return skill_dir


class ToolAwareChatProvider:
    """Chat provider that emits a tool call only when the skill is present."""

    supports_system_role = True
    model = "tool-model"

    def __init__(self):
        self.tools_seen = []

    def complete(self, prompt: str):
        return ProviderResult(output="no tools")

    def complete_chat(self, system, user, tools=None):
        self.tools_seen.append(tools)
        if system and "search-skill" in system:
            return ProviderResult(
                output="",
                provider="fake",
                model=self.model,
                tool_calls=parse_tool_calls(
                    [
                        {
                            "type": "function",
                            "function": {
                                "name": "search",
                                "arguments": '{"query": "latest revenue"}',
                            },
                        }
                    ]
                ),
            )
        return ProviderResult(
            output="I would guess.", provider="fake", model=self.model
        )


def test_runner_grades_tool_assertions_from_captured_tool_calls(tmp_path):
    skill_dir = write_tool_skill(tmp_path)
    provider = ToolAwareChatProvider()

    result = run_skill_evals(skill_dir, target_provider=provider, baseline=True)

    # Tools were forwarded to the provider on every run.
    assert all(tools is not None and len(tools) == 1 for tools in provider.tools_seen)

    with_run = next(run for run in result.runs if run.mode == "with_skill")
    without_run = next(run for run in result.runs if run.mode == "without_skill")
    assert with_run.passed
    assert [a.type for a in with_run.assertions] == ["tool", "tool"]
    assert not without_run.passed
    assert "not called" in without_run.assertions[0].evidence
    assert result.summary["skill_uplift"]["pass_rate_delta"] == 1.0
