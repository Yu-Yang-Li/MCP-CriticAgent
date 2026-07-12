"""Edge-case tests for the shipped skill-criticagent grading scripts,
run as real subprocesses the way a host agent would invoke them."""

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GRADE_RUNS = REPO_ROOT / "skills" / "skill-criticagent" / "scripts" / "grade_runs.py"
GRADE_TRIGGERS = (
    REPO_ROOT / "skills" / "skill-criticagent" / "scripts" / "grade_triggers.py"
)


def run_script(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=REPO_ROOT,
        timeout=120,
    )


def write_skill(root: Path, cases) -> Path:
    skill_dir = root / "target-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: target-skill
description: Target skill for script tests. Use when testing scripts.
---

# Target Skill
""",
        encoding="utf-8",
    )
    (skill_dir / "evals" / "evals.json").write_text(
        json.dumps({"skill_name": "target-skill", "evals": cases}),
        encoding="utf-8",
    )
    return skill_dir


def test_grade_runs_prefix_collision_matches_longest_prompt(tmp_path):
    """A case whose prompt is a prefix of another must not steal its runs."""

    skill_dir = write_skill(
        tmp_path,
        [
            {
                "id": "short",
                "prompt": "Do X",
                "assertions": [{"type": "contains", "value": "SHORT-ANSWER"}],
            },
            {
                "id": "long",
                "prompt": "Do X carefully with 中文上下文 and extra care",
                "assertions": [{"type": "contains", "value": "LONG-ANSWER"}],
            },
        ],
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "runs": [
                    {
                        "prompt": "Do X",
                        "with_skill": {"output": "SHORT-ANSWER"},
                        "without_skill": {"output": "nope"},
                    },
                    {
                        "prompt": "Do X carefully with 中文上下文 and extra care",
                        "with_skill": {"output": "LONG-ANSWER"},
                        "without_skill": {"output": "nope"},
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    completed = run_script(GRADE_RUNS, str(skill_dir), str(manifest))

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    per_case = {(run["case_id"], run["mode"]): run["passed"] for run in result["runs"]}
    # Both cases pass with_skill only if each got ITS OWN recorded output.
    assert per_case[("short", "with_skill")] is True
    assert per_case[("long", "with_skill")] is True
    assert result["summary"]["skill_uplift"]["pass_rate_delta"] == 1.0


def test_grade_runs_observes_manifest_tool_calls_and_output_files(tmp_path):
    outputs_dir = tmp_path / "outputs"
    outputs_dir.mkdir()
    (outputs_dir / "report.md").write_text("verified evidence", encoding="utf-8")
    prompt = "Read the source and write report.md"
    skill_dir = write_skill(
        tmp_path,
        [
            {
                "id": "real",
                "prompt": prompt,
                "tool_assertions": [
                    {"type": "tool-called", "name": "read_file"},
                    {
                        "type": "tool-arg-equals",
                        "name": "write_file",
                        "path": "path",
                        "value": "report.md",
                    },
                ],
                "file_assertions": [
                    {"type": "file-exists", "path": "report.md"},
                    {
                        "type": "file-contains",
                        "path": "report.md",
                        "value": "verified evidence",
                    },
                ],
            }
        ],
    )
    calls = [
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "arguments": json.dumps({"path": "source.md"}),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "arguments": json.dumps({"path": "report.md"}),
            },
        },
    ]
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "runs": [
                    {
                        "prompt": prompt,
                        "with_skill": {
                            "output": "done",
                            "outputs_dir": str(outputs_dir),
                            "tool_calls": calls,
                        },
                        "without_skill": {"output": "baseline"},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    completed = run_script(GRADE_RUNS, str(skill_dir), str(manifest))

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    runs = {(run["case_id"], run["mode"]): run for run in result["runs"]}
    assert runs[("real", "with_skill")]["passed"] is True
    assert runs[("real", "without_skill")]["passed"] is False


def test_grade_runs_missing_evals_gives_friendly_error(tmp_path):
    skill_dir = tmp_path / "no-evals-skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: no-evals-skill\ndescription: x. Use when x.\n---\n\n# X\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"runs": [{"prompt": "p", "with_skill": {"output": "o"}}]}),
        encoding="utf-8",
    )

    completed = run_script(GRADE_RUNS, str(skill_dir), str(manifest))

    assert completed.returncode != 0
    assert "evals/evals.json" in completed.stderr
    assert "Traceback" not in completed.stderr


def test_grade_runs_unmatched_prompt_gives_friendly_error(tmp_path):
    skill_dir = write_skill(
        tmp_path,
        [
            {
                "id": "a",
                "prompt": "The real prompt",
                "assertions": [{"type": "contains", "value": "x"}],
            }
        ],
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {"runs": [{"prompt": "A different prompt", "with_skill": {"output": "x"}}]}
        ),
        encoding="utf-8",
    )

    completed = run_script(GRADE_RUNS, str(skill_dir), str(manifest))

    assert completed.returncode != 0
    assert "EXACT prompt" in completed.stderr


def test_grade_triggers_prefix_collision_and_distractors(tmp_path):
    skill_dir = write_skill(tmp_path, [{"id": "x", "prompt": "p", "assertions": ["x"]}])
    sibling = tmp_path / "sibling-skill"
    sibling.mkdir()
    (sibling / "SKILL.md").write_text(
        "---\nname: sibling-skill\ndescription: Sibling. Use when sibling.\n---\n\n# S\n",
        encoding="utf-8",
    )
    decisions = tmp_path / "decisions.json"
    decisions.write_text(
        json.dumps(
            [
                {
                    "query": "evaluate this",
                    "should_trigger": False,
                    "decisions": ["none", "none", "none"],
                },
                {
                    "query": "evaluate this target skill thing please",
                    "should_trigger": True,
                    "decisions": ["target-skill", "target-skill", "none"],
                },
            ]
        ),
        encoding="utf-8",
    )

    completed = run_script(
        GRADE_TRIGGERS,
        str(skill_dir),
        str(decisions),
        "--distractors-root",
        str(tmp_path),
    )

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["summary"]["accuracy"] == 1.0
    by_query = {r["query"]: r for r in result["results"]}
    # Longest-first matching: the long query got its own 2/3 decisions.
    assert by_query["evaluate this target skill thing please"]["triggers"] == 2


def test_grade_triggers_accuracy_below_one_exits_nonzero(tmp_path):
    skill_dir = write_skill(tmp_path, [{"id": "x", "prompt": "p", "assertions": ["x"]}])
    decisions = tmp_path / "decisions.json"
    decisions.write_text(
        json.dumps(
            [
                {
                    "query": "should trigger but never does",
                    "should_trigger": True,
                    "decisions": ["none", "none", "none"],
                }
            ]
        ),
        encoding="utf-8",
    )

    completed = run_script(GRADE_TRIGGERS, str(skill_dir), str(decisions))

    assert completed.returncode == 1
    assert "trigger accuracy" in completed.stderr
