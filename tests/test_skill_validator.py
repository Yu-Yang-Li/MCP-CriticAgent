from pathlib import Path

from src.core.skill_validator import (
    discover_skill_dirs,
    validate_skill_collection,
    validate_skill_dir,
)


def write_skill(root: Path, name: str, body: str) -> Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(body, encoding="utf-8")
    return skill_dir


def test_valid_skill_passes_strict_validation(tmp_path):
    skill_dir = write_skill(
        tmp_path,
        "pdf-processing",
        """---
name: pdf-processing
description: Extract PDF text, fill forms, and merge files. Use when handling PDF documents.
---

# PDF Processing

Use scripts/extract.py when text extraction is needed.
""",
    )
    scripts = skill_dir / "scripts"
    scripts.mkdir()
    (scripts / "extract.py").write_text("print('ok')\n", encoding="utf-8")

    result = validate_skill_dir(skill_dir, strict=True)

    assert result.valid is True
    assert result.errors == []
    assert result.name == "pdf-processing"
    assert result.summary["referenced_files"] == ["scripts/extract.py"]


def test_strict_validation_reports_missing_frontmatter_fields(tmp_path):
    skill_dir = write_skill(
        tmp_path,
        "bad-skill",
        """---
name: other-name
---

# Bad Skill
""",
    )

    result = validate_skill_dir(skill_dir, strict=True)

    assert result.valid is False
    assert "Missing required field in frontmatter: description" in result.errors
    assert (
        "Directory name 'bad-skill' must match skill name 'other-name'" in result.errors
    )


def test_validation_reports_missing_referenced_file(tmp_path):
    skill_dir = write_skill(
        tmp_path,
        "report-maker",
        """---
name: report-maker
description: Build reports from source data. Use when a user asks for report generation.
---

Read references/reporting.md before writing the final report.
""",
    )

    result = validate_skill_dir(skill_dir, strict=True)

    assert result.valid is False
    assert "Referenced file does not exist: references/reporting.md" in result.errors


def test_block_scalar_description_parses_like_openai_plugins_skills(tmp_path):
    """openai/plugins skills use `description: >` folded block scalars."""

    skill_dir = write_skill(
        tmp_path,
        "earnings-brief",
        """---
name: earnings-brief
description: >
  Produce an earnings call summary report for 2-5 companies.
  Use this skill whenever the user asks to summarize earnings calls
  or analyze transcripts across peers.
---

# Earnings Brief
""",
    )

    result = validate_skill_dir(skill_dir, strict=True)

    assert result.valid is True
    assert result.errors == []
    assert result.description.startswith("Produce an earnings call summary")
    assert "analyze transcripts across peers." in result.description
    # Folded scalar joins lines with spaces, not newlines.
    assert "\n" not in result.description


def test_literal_block_scalar_preserves_newlines(tmp_path):
    skill_dir = write_skill(
        tmp_path,
        "literal-skill",
        """---
name: literal-skill
description: |
  Line one.
  Line two.
---

# Literal
""",
    )

    result = validate_skill_dir(skill_dir, strict=True)

    assert result.valid is True
    assert result.description == "Line one.\nLine two."


def test_collection_validation_discovers_skills_and_skips_venv(tmp_path):
    skills_root = tmp_path / ".agents" / "skills"
    skills_root.mkdir(parents=True)
    write_skill(
        skills_root,
        "good-skill",
        """---
name: good-skill
description: Good skill for collection discovery. Use when validating repos.
---

# Good Skill
""",
    )
    write_skill(
        skills_root,
        "bad-skill",
        """---
name: wrong-name
description: Bad skill for collection discovery. Use when validating repos.
---

# Bad Skill
""",
    )
    write_skill(
        tmp_path / ".venv" / "Lib",
        "ignored-skill",
        """---
name: ignored-skill
description: This virtualenv skill should not be discovered.
---

# Ignored
""",
    )

    discovered = discover_skill_dirs(tmp_path)
    result = validate_skill_collection(tmp_path, strict=True)

    assert [path.name for path in discovered] == ["bad-skill", "good-skill"]
    assert result.valid is False
    assert result.total_skills == 2
    assert result.valid_count == 1
    assert result.invalid_count == 1
    assert [skill.name for skill in result.skills] == ["wrong-name", "good-skill"]
