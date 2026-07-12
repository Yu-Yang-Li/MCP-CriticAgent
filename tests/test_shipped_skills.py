"""Dogfood regression: the two skills this repo ships must always pass the
repo's own validator (spec compliance, script health, security scan)."""

import json
from pathlib import Path

from src.core.skill_validator import validate_skill_collection, validate_skill_dir

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = REPO_ROOT / "skills"


def test_shipped_skills_collection_is_healthy():
    result = validate_skill_collection(SKILLS_ROOT, strict=True)

    assert result.total_skills == 2
    assert result.valid is True, [
        (skill.path, skill.errors) for skill in result.skills if not skill.valid
    ]


def test_shipped_skill_names_match_directories():
    for skill_dir in ("skill-criticagent", "mcp-criticagent"):
        result = validate_skill_dir(SKILLS_ROOT / skill_dir, strict=True)
        assert result.valid, (skill_dir, result.errors)
        assert result.name == skill_dir


def test_shipped_eval_files_parse():
    from src.core.skill_runner import _load_eval_cases
    from src.core.skill_trigger import load_trigger_queries

    for skill_dir in ("skill-criticagent", "mcp-criticagent"):
        cases = _load_eval_cases(SKILLS_ROOT / skill_dir)
        assert cases, skill_dir
        queries = load_trigger_queries(
            SKILLS_ROOT / skill_dir / "evals" / "trigger_queries.json"
        )
        positives = [q for q in queries if q.should_trigger]
        negatives = [q for q in queries if not q.should_trigger]
        assert positives and negatives, skill_dir


def test_shipped_trigger_negatives_include_cross_skill_near_miss():
    """Each skill's should-not-trigger set must contain the other skill's
    domain as a near-miss (skill eval vs MCP eval confusion is the most
    likely real-world mis-trigger)."""

    sca = json.loads(
        (
            SKILLS_ROOT / "skill-criticagent" / "evals" / "trigger_queries.json"
        ).read_text(encoding="utf-8")
    )
    mca = json.loads(
        (SKILLS_ROOT / "mcp-criticagent" / "evals" / "trigger_queries.json").read_text(
            encoding="utf-8"
        )
    )

    sca_negatives = " ".join(q["query"].lower() for q in sca if not q["should_trigger"])
    mca_negatives = " ".join(q["query"].lower() for q in mca if not q["should_trigger"])
    assert "mcp" in sca_negatives
    assert "skill" in mca_negatives
