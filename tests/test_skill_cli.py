import json

from typer.testing import CliRunner

from src.main import app


def test_eval_skill_cli_returns_static_validation_report(tmp_path):
    skill_dir = tmp_path / "csv-analyzer"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        """---
name: csv-analyzer
description: Analyze CSV files and explain data quality issues. Use when working with CSV datasets.
---

# CSV Analyzer
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app, ["eval-skill", str(skill_dir), "--strict", "--json"]
    )

    assert result.exit_code == 0
    assert '"target_type": "skill"' in result.stdout
    assert '"valid": true' in result.stdout
    assert '"name": "csv-analyzer"' in result.stdout


def test_eval_skill_cli_exits_nonzero_for_invalid_skill(tmp_path):
    skill_dir = tmp_path / "Broken Skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text("# Missing frontmatter\n", encoding="utf-8")

    result = CliRunner().invoke(
        app, ["eval-skill", str(skill_dir), "--strict", "--json"]
    )

    assert result.exit_code == 1
    assert '"valid": false' in result.stdout
    assert "SKILL.md must start with YAML frontmatter" in result.stdout


def test_list_skills_cli_reports_collection_health(tmp_path):
    skills_root = tmp_path / ".agents" / "skills"
    skills_root.mkdir(parents=True)

    valid_skill = skills_root / "valid-skill"
    valid_skill.mkdir()
    (valid_skill / "SKILL.md").write_text(
        """---
name: valid-skill
description: Valid skill for repository health checks. Use when scanning skill collections.
---

# Valid Skill
""",
        encoding="utf-8",
    )

    invalid_skill = skills_root / "invalid-skill"
    invalid_skill.mkdir()
    (invalid_skill / "SKILL.md").write_text("# Missing frontmatter\n", encoding="utf-8")

    result = CliRunner().invoke(
        app, ["list-skills", str(tmp_path), "--health", "--strict", "--json"]
    )

    assert result.exit_code == 1
    assert '"target_type": "skill_collection"' in result.stdout
    assert '"total_skills": 2' in result.stdout
    assert '"valid_count": 1' in result.stdout
    assert '"invalid_count": 1' in result.stdout
    assert "SKILL.md must start with YAML frontmatter" in result.stdout


def test_eval_skill_cli_can_run_evals_with_static_outputs(tmp_path):
    skill_dir = tmp_path / "revenue-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: revenue-skill
description: Analyze revenue data. Use when the user asks for revenue analysis.
---

# Revenue Skill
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
                        "prompt": "Summarize revenue.",
                        "expected_output": "correct revenue answer",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        [
            "eval-skill",
            str(skill_dir),
            "--strict",
            "--json",
            "--run-evals",
            "--target-output",
            "correct revenue answer",
            "--baseline-output",
            "wrong answer",
        ],
    )

    assert result.exit_code == 0
    assert '"eval_run"' in result.stdout
    assert '"with_skill"' in result.stdout
    assert '"without_skill"' in result.stdout
    assert '"pass_rate": 1.0' in result.stdout
    assert '"pass_rate": 0.0' in result.stdout
    assert '"report"' in result.stdout
    assert '"pass_rate_delta": 1.0' in result.stdout


def test_eval_skill_cli_writes_json_report_to_output_file(tmp_path):
    skill_dir = tmp_path / "revenue-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: revenue-skill
description: Analyze revenue data. Use when the user asks for revenue analysis.
---

# Revenue Skill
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
                        "prompt": "Summarize revenue.",
                        "expected_output": "correct revenue answer",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    report_path = tmp_path / "reports" / "revenue-skill.json"

    result = CliRunner().invoke(
        app,
        [
            "eval-skill",
            str(skill_dir),
            "--strict",
            "--run-evals",
            "--target-output",
            "correct revenue answer",
            "--baseline-output",
            "wrong answer",
            "--output",
            str(report_path),
        ],
    )

    assert result.exit_code == 0
    assert report_path.exists()
    saved = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved["target_type"] == "skill"
    assert saved["valid"] is True
    assert saved["report"]["skill_valid"] is True
    assert saved["report"]["with_skill_pass_rate"] == 1.0
    assert saved["report"]["without_skill_pass_rate"] == 0.0
    assert saved["report"]["pass_rate_delta"] == 1.0
    assert saved["report"]["skill_improved_over_baseline"] is True
    assert saved["report"]["provider_usage"]["calls"] == 2
    assert saved["report"]["failed_runs"] == [
        {
            "case_id": "basic",
            "mode": "without_skill",
            "iteration": 1,
            "failed_assertions": [
                {
                    "type": "contains",
                    "value": "correct revenue answer",
                    "evidence": "Output does not contain 'correct revenue answer'",
                }
            ],
        }
    ]


def test_eval_skill_cli_check_triggers_reports_accuracy(tmp_path):
    skill_dir = tmp_path / "csv-analyzer"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: csv-analyzer
description: Analyze CSV files and explain data quality issues. Use for spreadsheets.
---

# CSV Analyzer
""",
        encoding="utf-8",
    )
    (skill_dir / "evals" / "trigger_queries.json").write_text(
        json.dumps(
            [
                {"query": "analyze my csv of q3 sales", "should_trigger": True},
                {"query": "write a fibonacci function", "should_trigger": False},
            ]
        ),
        encoding="utf-8",
    )

    # Trigger probe prompts contain the catalog's <skill> tags, so the
    # StaticOutputProvider always answers with with_skill_output; make it name
    # the skill so every probe counts as triggered.
    result = CliRunner().invoke(
        app,
        [
            "eval-skill",
            str(skill_dir),
            "--strict",
            "--json",
            "--check-triggers",
            "--target-output",
            "activate csv-analyzer",
            "--trigger-runs",
            "1",
        ],
    )

    # Provider always names the skill: positive query passes, negative fails.
    assert result.exit_code == 1
    assert '"trigger_run"' in result.stdout
    assert '"accuracy": 0.5' in result.stdout
    assert '"should_trigger_pass_rate": 1.0' in result.stdout
    assert '"should_not_trigger_pass_rate": 0.0' in result.stdout


def test_eval_skill_cli_iterations_flag_adds_benchmark(tmp_path):
    skill_dir = tmp_path / "revenue-skill"
    (skill_dir / "evals").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: revenue-skill
description: Analyze revenue data. Use when the user asks for revenue analysis.
---

# Revenue Skill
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
                        "prompt": "Summarize revenue.",
                        "expected_output": "correct revenue answer",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        [
            "eval-skill",
            str(skill_dir),
            "--strict",
            "--json",
            "--run-evals",
            "--target-output",
            "correct revenue answer",
            "--baseline-output",
            "wrong answer",
            "--iterations",
            "2",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["eval_run"]["summary"]["iterations"] == 2
    run_summary = payload["eval_run"]["summary"]["benchmark"]["run_summary"]
    assert run_summary["with_skill"]["pass_rate"]["mean"] == 1.0
    assert run_summary["with_skill"]["pass_rate"]["stddev"] == 0.0
    assert run_summary["delta"]["pass_rate"] == 1.0
    # 1 case x 2 modes x 2 iterations
    assert payload["report"]["provider_usage"]["calls"] == 4
