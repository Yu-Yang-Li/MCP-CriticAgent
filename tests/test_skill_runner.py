import json
from pathlib import Path

from src.core.skill_runner import (
    LlmJudge,
    run_skill_evals,
)


class PromptAwareProvider:
    def __init__(self):
        self.prompts = []

    def complete(self, prompt: str):
        self.prompts.append(prompt)
        if "<skill" in prompt:
            return "The answer uses the revenue skill."
        return "The answer misses the required detail."


def write_eval_skill(root: Path) -> Path:
    skill_dir = root / "revenue-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: revenue-skill
description: Analyze revenue data. Use when the user asks for revenue analysis.
---

# Revenue Skill

Always mention the revenue skill when answering.
""",
        encoding="utf-8",
    )
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "basic",
                        "prompt": "Summarize the revenue trend.",
                        "expected_output": "uses the revenue skill",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return skill_dir


def test_run_skill_evals_compares_with_skill_against_baseline(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    provider = PromptAwareProvider()

    result = run_skill_evals(skill_dir, target_provider=provider, baseline=True)

    assert result.total_cases == 1
    assert result.summary["with_skill"]["pass_rate"] == 1.0
    assert result.summary["without_skill"]["pass_rate"] == 0.0
    assert len(result.runs) == 2
    assert "<skill" in provider.prompts[0]
    assert "Revenue Skill" in provider.prompts[0]
    assert "<skill" not in provider.prompts[1]
    assert result.summary["skill_uplift"] == {
        "pass_rate_delta": 1.0,
        "total_tokens_delta": 0,
        "duration_ms_delta": 0,
        "improved": True,
    }
    assert result.summary["provider_usage"]["calls"] == 2


def write_structured_assertion_skill(root: Path) -> Path:
    skill_dir = root / "format-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: format-skill
description: Format answers. Use when the user asks for formatted output.
---

# Format Skill
""",
        encoding="utf-8",
    )
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "format-skill",
                "evals": [
                    {
                        "id": "structured",
                        "prompt": "Report the total.",
                        "assertions": [
                            {"type": "contains", "value": "total: 42"},
                            {"type": "not_contains", "value": "error"},
                            {"type": "regex", "value": r"total: \d+"},
                        ],
                    },
                    {
                        "id": "exact",
                        "prompt": "Reply exactly with DONE.",
                        "assertions": [{"type": "equals", "value": "DONE"}],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    return skill_dir


class CaseAwareProvider:
    def complete(self, prompt: str):
        if "Report the total." in prompt:
            return "The result is total: 42."
        return "DONE"


def test_run_skill_evals_supports_structured_assertion_types(tmp_path):
    skill_dir = write_structured_assertion_skill(tmp_path)

    result = run_skill_evals(
        skill_dir, target_provider=CaseAwareProvider(), baseline=False
    )

    assert result.summary["with_skill"]["pass_rate"] == 1.0
    structured_run = result.runs[0]
    assert [a.type for a in structured_run.assertions] == [
        "contains",
        "not_contains",
        "regex",
    ]
    assert all(a.passed for a in structured_run.assertions)


def test_run_skill_evals_fails_not_contains_when_forbidden_text_present(tmp_path):
    skill_dir = write_structured_assertion_skill(tmp_path)

    class ErrorProvider:
        def complete(self, prompt: str):
            if "Report the total." in prompt:
                return "error: total: 42"
            return "DONE"

    result = run_skill_evals(skill_dir, target_provider=ErrorProvider(), baseline=False)

    failed_run = result.runs[0]
    assert not failed_run.passed
    failed = [a for a in failed_run.assertions if not a.passed]
    assert len(failed) == 1
    assert failed[0].type == "not_contains"


def test_run_skill_evals_injects_case_files_into_both_modes(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    files_dir = skill_dir / "evals" / "files"
    files_dir.mkdir()
    (files_dir / "q3.csv").write_text("month,revenue\n2026-07,1200\n", encoding="utf-8")
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "with-file",
                        "prompt": "Summarize the attached revenue file.",
                        "files": ["evals/files/q3.csv"],
                        "expected_output": "uses the revenue skill",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    provider = PromptAwareProvider()

    run_skill_evals(skill_dir, target_provider=provider, baseline=True)

    for prompt in provider.prompts:
        assert '<file path="evals/files/q3.csv" kind="text"' in prompt
        assert "month,revenue" in prompt
        assert "---USER PROMPT---" in prompt


def test_run_skill_evals_rejects_case_file_escaping_skill_dir(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "escape",
                        "prompt": "Read the file.",
                        "files": ["../secret.txt"],
                        "expected_output": "anything",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    try:
        run_skill_evals(skill_dir, target_provider=PromptAwareProvider(), baseline=True)
    except ValueError as exc:
        assert "escapes skill directory" in str(exc)
    else:
        raise AssertionError("Expected ValueError for path escape")


def test_run_skill_evals_summary_reports_uplift_and_provider_usage(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    provider = PromptAwareProvider()

    result = run_skill_evals(skill_dir, target_provider=provider, baseline=True)

    uplift = result.summary["skill_uplift"]
    assert uplift["pass_rate_delta"] == 1.0
    assert uplift["improved"] is True

    usage = result.summary["provider_usage"]
    assert usage["providers"] == ["local"]
    assert usage["models"] == ["static"]
    assert usage["calls"] == 2


def test_run_skill_evals_injects_case_files_into_prompt(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    fixtures_dir = skill_dir / "evals" / "fixtures"
    fixtures_dir.mkdir()
    (fixtures_dir / "q3.csv").write_text("month,revenue\nJul,100\n", encoding="utf-8")
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "with-file",
                        "prompt": "Summarize the attached revenue file.",
                        "expected_output": "uses the revenue skill",
                        "files": ["evals/fixtures/q3.csv"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    provider = PromptAwareProvider()

    run_skill_evals(skill_dir, target_provider=provider, baseline=True)

    for prompt in provider.prompts:
        assert '<file path="evals/fixtures/q3.csv" kind="text"' in prompt
        assert "month,revenue" in prompt
        assert "---USER PROMPT---" in prompt


def test_run_skill_evals_rejects_files_escaping_skill_dir(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "escape",
                        "prompt": "Read the file.",
                        "expected_output": "x",
                        "files": ["../secret.txt"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    try:
        run_skill_evals(
            skill_dir, target_provider=PromptAwareProvider(), baseline=False
        )
    except ValueError as exc:
        assert "escapes skill directory" in str(exc)
    else:
        raise AssertionError("Expected ValueError for path escape")


def test_run_skill_evals_supports_structured_assertions(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "structured",
                        "prompt": "Summarize the revenue trend.",
                        "assertions": [
                            {"type": "contains", "value": "revenue skill"},
                            {"type": "not_contains", "value": "apology"},
                            {"type": "regex", "value": r"revenue\s+skill"},
                            "not-contains: refusal",
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    provider = PromptAwareProvider()

    result = run_skill_evals(skill_dir, target_provider=provider, baseline=False)

    run = result.runs[0]
    assert run.passed
    assert [assertion.type for assertion in run.assertions] == [
        "contains",
        "not_contains",
        "regex",
        "not_contains",
    ]


def test_run_skill_evals_routes_free_form_assertions_to_judge(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "judged",
                        "prompt": "Summarize the revenue trend.",
                        "assertions": [
                            "The answer explains the revenue trend clearly",
                            {"type": "contains", "value": "revenue"},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    class ScriptedJudge:
        model = "judge-model"

        def __init__(self):
            self.calls = []

        def complete(self, prompt: str):
            self.calls.append(prompt)
            return json.dumps(
                {
                    "assertion_results": [
                        {
                            "text": "The answer explains the revenue trend clearly",
                            "passed": True,
                            "evidence": "quotes the trend explanation",
                        }
                    ]
                }
            )

    judge_provider = ScriptedJudge()
    result = run_skill_evals(
        skill_dir,
        target_provider=PromptAwareProvider(),
        baseline=False,
        judge=LlmJudge(judge_provider),
    )

    run = result.runs[0]
    assert run.passed
    types = [assertion.type for assertion in run.assertions]
    assert types == ["contains", "rubric"]
    # Judge saw only the free-form assertion, not the deterministic one.
    assert len(judge_provider.calls) == 1
    assert "explains the revenue trend" in judge_provider.calls[0]
    assert result.summary["grading"] == {
        "judge_enabled": True,
        "judge_model": "judge-model",
    }


def test_run_skill_evals_free_form_assertions_degrade_to_contains_without_judge(
    tmp_path,
):
    skill_dir = write_eval_skill(tmp_path)
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "no-judge",
                        "prompt": "Summarize the revenue trend.",
                        "assertions": ["revenue skill"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = run_skill_evals(
        skill_dir, target_provider=PromptAwareProvider(), baseline=False
    )

    run = result.runs[0]
    assert run.passed
    assert run.assertions[0].type == "contains"
    assert result.summary["grading"] == {"judge_enabled": False, "judge_model": None}


def test_skill_system_message_includes_references_and_script_manifest(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    references_dir = skill_dir / "references"
    references_dir.mkdir()
    (references_dir / "guide.md").write_text(
        "Detailed revenue methodology.", encoding="utf-8"
    )
    scripts_dir = skill_dir / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "analyze.py").write_text(
        "#!/usr/bin/env python3\nprint('secret body')\n", encoding="utf-8"
    )
    provider = PromptAwareProvider()

    run_skill_evals(skill_dir, target_provider=provider, baseline=True)

    with_skill_prompt = provider.prompts[0]
    assert '<reference path="references/guide.md" kind="text"' in with_skill_prompt
    assert "Detailed revenue methodology." in with_skill_prompt
    assert '<script path="scripts/analyze.py" kind="text"' in with_skill_prompt
    assert "#!/usr/bin/env python3" in with_skill_prompt
    # Script bodies are not inlined, only the shebang manifest line.
    assert "secret body" not in with_skill_prompt
    without_skill_prompt = provider.prompts[1]
    assert "<reference" not in without_skill_prompt


def test_missing_and_binary_eval_files_degrade_to_kind_markers(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    fixtures_dir = skill_dir / "evals" / "fixtures"
    fixtures_dir.mkdir()
    (fixtures_dir / "blob.bin").write_bytes(b"\x00\x01\x02")
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "kinds",
                        "prompt": "Use the files.",
                        "expected_output": "uses the revenue skill",
                        "files": [
                            "evals/fixtures/blob.bin",
                            "evals/fixtures/nope.csv",
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    provider = PromptAwareProvider()

    run_skill_evals(skill_dir, target_provider=provider, baseline=False)

    prompt = provider.prompts[0]
    assert 'kind="binary-skipped"' in prompt
    assert (
        '<file path="evals/fixtures/nope.csv" kind="missing">missing</file>' in prompt
    )


def test_run_skill_evals_accepts_expectations_key(tmp_path):
    """openai/plugins skills use `expectations` instead of `assertions`."""

    skill_dir = write_eval_skill(tmp_path)
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "openai-style",
                        "prompt": "Summarize the revenue trend.",
                        "expectations": [
                            "revenue skill",
                            {"type": "not_contains", "value": "apology"},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = run_skill_evals(
        skill_dir, target_provider=PromptAwareProvider(), baseline=False
    )

    run = result.runs[0]
    assert run.passed
    assert [assertion.type for assertion in run.assertions] == [
        "not_contains",
        "contains",
    ]


def test_run_skill_evals_iterations_produce_benchmark_stats(tmp_path):
    skill_dir = write_eval_skill(tmp_path)

    class AlternatingProvider:
        """Passes on odd calls, fails on even calls, per mode-pair."""

        def __init__(self):
            self.calls = 0

        def complete(self, prompt: str):
            self.calls += 1
            if "<skill" not in prompt:
                return "baseline misses"
            if self.calls % 4 == 1:
                return "The answer uses the revenue skill."
            return "The answer misses it."

    result = run_skill_evals(
        skill_dir,
        target_provider=AlternatingProvider(),
        baseline=True,
        iterations=2,
    )

    assert result.summary["iterations"] == 2
    assert len(result.runs) == 4  # 1 case x 2 modes x 2 iterations
    assert [run.iteration for run in result.runs if run.mode == "with_skill"] == [1, 2]

    benchmark = result.summary["benchmark"]["run_summary"]
    with_stats = benchmark["with_skill"]["pass_rate"]
    assert with_stats["mean"] == 0.5
    assert with_stats["stddev"] == 0.5
    assert with_stats["min"] == 0.0
    assert with_stats["max"] == 1.0
    assert benchmark["delta"]["pass_rate"] == 0.5

    # Coarse per-mode pass_rate still reflects all runs.
    assert result.summary["with_skill"]["total"] == 2
    assert result.summary["with_skill"]["pass_rate"] == 0.5


def test_run_skill_evals_single_iteration_benchmark_has_zero_stddev(tmp_path):
    skill_dir = write_eval_skill(tmp_path)

    result = run_skill_evals(
        skill_dir, target_provider=PromptAwareProvider(), baseline=True
    )

    benchmark = result.summary["benchmark"]["run_summary"]
    assert benchmark["with_skill"]["pass_rate"] == {
        "mean": 1.0,
        "stddev": 0.0,
        "min": 1.0,
        "max": 1.0,
    }
    assert benchmark["delta"]["pass_rate"] == 1.0


def test_run_skill_evals_equals_assertion_requires_exact_output(tmp_path):
    skill_dir = write_eval_skill(tmp_path)
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "revenue-skill",
                "evals": [
                    {
                        "id": "exact",
                        "prompt": "Reply with PONG.",
                        "assertions": [{"type": "equals", "value": "PONG"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    class ExactProvider:
        def complete(self, prompt: str):
            return "  PONG  "

    result = run_skill_evals(skill_dir, target_provider=ExactProvider(), baseline=False)

    assert result.runs[0].passed
