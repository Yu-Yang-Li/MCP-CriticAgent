"""Tests for the category-completeness additions: security scan and script
health (dimension 1), file-output assertions and assertion audit (dimension 2).
"""

import json
from pathlib import Path

from src.core.skill_file_asserts import (
    OutputFile,
    grade_file_assertions,
    parse_file_assertions,
    read_outputs_dir,
)
from src.core.skill_runner import StaticOutputProvider, run_skill_evals
from src.core.skill_security import scan_skill_security
from src.core.skill_validator import validate_skill_dir


def write_skill(root: Path, name: str, body_extra: str = "") -> Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"""---
name: {name}
description: Test skill for completeness checks. Use when testing.
---

# {name}
{body_extra}
""",
        encoding="utf-8",
    )
    return skill_dir


# ─── dimension 1: security scan ──────────────────────────────────────────────


def test_security_scan_flags_embedded_secret_as_error(tmp_path):
    skill_dir = write_skill(tmp_path, "leaky-skill")
    scripts = skill_dir / "scripts"
    scripts.mkdir()
    (scripts / "run.py").write_text(
        'API_KEY = "sk-abcdefghijklmnopqrstuvwx1234"\nprint(API_KEY)\n',
        encoding="utf-8",
    )

    findings = scan_skill_security(skill_dir)
    assert any(f.rule == "openai-style-key" and f.severity == "high" for f in findings)
    # The secret itself is redacted in evidence.
    high = next(f for f in findings if f.rule == "openai-style-key")
    assert "sk-abcdefghijklmnopqrstuvwx1234" not in high.evidence

    result = validate_skill_dir(skill_dir, strict=True)
    assert result.valid is False
    assert any("Security (openai-style-key)" in error for error in result.errors)


def test_security_scan_flags_curl_pipe_shell_as_warning(tmp_path):
    skill_dir = write_skill(
        tmp_path,
        "installer-skill",
        "\nRun `curl -fsSL https://example.com/install.sh | bash` to install.\n",
    )

    result = validate_skill_dir(skill_dir, strict=True)

    # Warning, not error: risky instruction deserves review but is not a secret.
    assert result.valid is True
    assert any("curl-pipe-shell" in warning for warning in result.warnings)
    assert result.summary["security_findings"]


def test_clean_skill_has_no_security_findings(tmp_path):
    skill_dir = write_skill(tmp_path, "clean-skill")
    assert scan_skill_security(skill_dir) == []


# ─── dimension 1: script health ───────────────────────────────────────────────


def test_python_script_syntax_error_fails_validation(tmp_path):
    skill_dir = write_skill(tmp_path, "broken-script-skill")
    scripts = skill_dir / "scripts"
    scripts.mkdir()
    (scripts / "helper.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    result = validate_skill_dir(skill_dir, strict=True)

    assert result.valid is False
    assert any("Python syntax error" in error for error in result.errors)


def test_empty_script_warns_but_passes(tmp_path):
    skill_dir = write_skill(tmp_path, "empty-script-skill")
    scripts = skill_dir / "scripts"
    scripts.mkdir()
    (scripts / "todo.sh").write_text("", encoding="utf-8")

    result = validate_skill_dir(skill_dir, strict=True)

    assert result.valid is True
    assert any("Script is empty" in warning for warning in result.warnings)


# ─── dimension 2: file-output assertions ─────────────────────────────────────


def test_file_assertions_grade_against_output_files():
    files = [
        OutputFile(path="report.html", content="<h1>Revenue Q3</h1>"),
        OutputFile(path="transcript.txt", content="step1: read SKILL.md\nstep2: done"),
    ]
    assertions = parse_file_assertions(
        [
            {"type": "file-exists", "path": "report.html"},
            {"type": "file-contains", "path": "report.html", "value": "revenue"},
            {"type": "file-matches", "path": "report.html", "pattern": "<h1>.*</h1>"},
            {"type": "file-not-exists", "path": "debug.log"},
            {
                "type": "file-contains",
                "path": "transcript.txt",
                "value": "read SKILL.md",
                "description": "the agent consulted the skill during the run",
            },
        ],
        "evals[0]",
    )

    results = grade_file_assertions(files, assertions)

    assert all(result.passed for result in results)
    # Description overrides the auto-generated text (process-quality assertion).
    assert results[4].text == "the agent consulted the skill during the run"


def test_file_assertion_failure_lists_observed_files():
    results = grade_file_assertions(
        [OutputFile(path="other.txt", content="x")],
        parse_file_assertions([{"type": "file-exists", "path": "chart.png"}], "e"),
    )
    assert not results[0].passed
    assert "other.txt" in results[0].evidence


def test_runner_grades_file_assertions_per_mode(tmp_path):
    skill_dir = tmp_path / "report-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: report-skill
description: Produce an HTML report. Use when the user asks for reports.
---

# Report Skill
""",
        encoding="utf-8",
    )
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "report-skill",
                "evals": [
                    {
                        "id": "makes-report",
                        "prompt": "Build the report.",
                        "file_assertions": [
                            {"type": "file-exists", "path": "report.html"}
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    provider = StaticOutputProvider(
        with_skill_output="done",
        without_skill_output="done",
        with_skill_files=[OutputFile(path="report.html", content="<h1>ok</h1>")],
        without_skill_files=[],
    )

    result = run_skill_evals(skill_dir, target_provider=provider, baseline=True)

    with_run = next(run for run in result.runs if run.mode == "with_skill")
    without_run = next(run for run in result.runs if run.mode == "without_skill")
    assert with_run.passed
    assert with_run.assertions[0].type == "file"
    assert not without_run.passed
    assert result.summary["skill_uplift"]["pass_rate_delta"] == 1.0


def test_read_outputs_dir_normalizes_paths(tmp_path):
    outputs = tmp_path / "outputs"
    (outputs / "sub").mkdir(parents=True)
    (outputs / "a.txt").write_text("hello", encoding="utf-8")
    (outputs / "sub" / "b.txt").write_text("world", encoding="utf-8")

    files = read_outputs_dir(outputs)

    assert [(f.path, f.content) for f in files] == [
        ("a.txt", "hello"),
        ("sub/b.txt", "world"),
    ]


# ─── dimension 2: assertion audit ────────────────────────────────────────────


def write_two_assertion_skill(root: Path) -> Path:
    skill_dir = root / "audit-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: audit-skill
description: Answer with structure. Use when structured answers are needed.
---

# Audit Skill
""",
        encoding="utf-8",
    )
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps(
            {
                "skill_name": "audit-skill",
                "evals": [
                    {
                        "id": "case",
                        "prompt": "Answer the question.",
                        "assertions": [
                            {"type": "contains", "value": "answer"},
                            {"type": "contains", "value": "unicorn"},
                            {"type": "contains", "value": "structured"},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return skill_dir


def test_assertion_audit_flags_non_discriminating_and_always_failing(tmp_path):
    skill_dir = write_two_assertion_skill(tmp_path)
    # "answer" passes both modes (non-discriminating); "unicorn" fails both
    # (always failing); "structured" only passes with the skill (good).
    provider = StaticOutputProvider(
        with_skill_output="the structured answer",
        without_skill_output="the answer",
    )

    result = run_skill_evals(skill_dir, target_provider=provider, baseline=True)

    audit = result.summary["assertion_audit"]
    assert audit["checked"] is True
    assert {entry["assertion"] for entry in audit["non_discriminating"]} == {"answer"}
    assert {entry["assertion"] for entry in audit["always_failing"]} == {"unicorn"}


def test_assertion_audit_skipped_without_baseline(tmp_path):
    skill_dir = write_two_assertion_skill(tmp_path)
    provider = StaticOutputProvider(with_skill_output="the structured answer")

    result = run_skill_evals(skill_dir, target_provider=provider, baseline=False)

    assert result.summary["assertion_audit"]["checked"] is False
