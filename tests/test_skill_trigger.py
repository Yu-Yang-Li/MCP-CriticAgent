import json
from pathlib import Path

from src.core.skill_trigger import (
    SkillCatalogEntry,
    build_skill_catalog,
    load_distractor_entries,
    load_trigger_queries,
    run_trigger_evals,
)


def write_skill(root: Path, name: str, description: str) -> Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    return skill_dir


def write_queries(path: Path, queries) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(queries), encoding="utf-8")
    return path


class KeywordTriggerProvider:
    """Simulates a model that picks the csv skill only for spreadsheet asks."""

    def __init__(self):
        self.prompts = []

    def complete(self, prompt: str):
        self.prompts.append(prompt)
        request = prompt.split("---USER REQUEST---", 1)[1].lower()
        if "csv" in request or "spreadsheet" in request:
            return "csv-analyzer"
        return "none"


def test_run_trigger_evals_scores_positive_and_negative_queries(tmp_path):
    skill_dir = write_skill(
        tmp_path, "csv-analyzer", "Analyze CSV files. Use for spreadsheet analysis."
    )
    queries = load_trigger_queries(
        write_queries(
            tmp_path / "queries.json",
            [
                {"query": "analyze my csv of sales data", "should_trigger": True},
                {
                    "query": "add a margin column to this spreadsheet",
                    "should_trigger": True,
                },
                {"query": "write a fibonacci function", "should_trigger": False},
            ],
        )
    )
    provider = KeywordTriggerProvider()

    result = run_trigger_evals(
        skill_dir, provider=provider, queries=queries, runs_per_query=3
    )

    assert result.skill_name == "csv-analyzer"
    assert result.total_queries == 3
    assert all(item.passed for item in result.results)
    assert result.summary == {
        "total": 3,
        "passed": 3,
        "failed": 0,
        "accuracy": 1.0,
        "should_trigger_pass_rate": 1.0,
        "should_not_trigger_pass_rate": 1.0,
    }
    # 3 queries x 3 runs
    assert len(provider.prompts) == 9
    assert "<available_skills>" in provider.prompts[0]
    assert "<name>csv-analyzer</name>" in provider.prompts[0]


def test_trigger_rate_threshold_decides_pass(tmp_path):
    skill_dir = write_skill(
        tmp_path, "csv-analyzer", "Analyze CSV files. Use for spreadsheet analysis."
    )
    queries = load_trigger_queries(
        write_queries(
            tmp_path / "queries.json",
            [{"query": "clean this csv please", "should_trigger": True}],
        )
    )

    class FlakyProvider:
        def __init__(self):
            self.calls = 0

        def complete(self, prompt: str):
            self.calls += 1
            # Triggers on 1 of 3 runs -> rate 0.33 < 0.5 -> should-trigger fails.
            return "csv-analyzer" if self.calls == 1 else "none"

    result = run_trigger_evals(
        skill_dir, provider=FlakyProvider(), queries=queries, runs_per_query=3
    )

    item = result.results[0]
    assert item.triggers == 1
    assert round(item.trigger_rate, 2) == 0.33
    assert item.passed is False
    assert result.summary["accuracy"] == 0.0


def test_false_trigger_on_negative_query_fails(tmp_path):
    skill_dir = write_skill(
        tmp_path, "csv-analyzer", "Analyze CSV files. Use for spreadsheet analysis."
    )
    queries = load_trigger_queries(
        write_queries(
            tmp_path / "queries.json",
            [{"query": "upload csv rows to postgres", "should_trigger": False}],
        )
    )

    class AlwaysTriggerProvider:
        def complete(self, prompt: str):
            return "I would activate csv-analyzer."

    result = run_trigger_evals(
        skill_dir, provider=AlwaysTriggerProvider(), queries=queries, runs_per_query=3
    )

    assert result.results[0].passed is False
    assert result.summary["should_not_trigger_pass_rate"] == 0.0


def test_catalog_includes_distractors_from_root(tmp_path):
    write_skill(
        tmp_path, "csv-analyzer", "Analyze CSV files. Use for spreadsheet analysis."
    )
    write_skill(tmp_path, "pdf-tools", "Extract PDF text. Use when handling PDFs.")

    distractors = load_distractor_entries(tmp_path, exclude_name="csv-analyzer")
    assert [entry.name for entry in distractors] == ["pdf-tools"]

    catalog = build_skill_catalog(
        [SkillCatalogEntry("csv-analyzer", "Analyze CSV files."), *distractors]
    )
    assert "<name>csv-analyzer</name>" in catalog
    assert "<name>pdf-tools</name>" in catalog


def test_load_trigger_queries_validates_shape(tmp_path):
    bad = write_queries(tmp_path / "bad.json", [{"query": "", "should_trigger": True}])
    try:
        load_trigger_queries(bad)
    except ValueError as exc:
        assert "query" in str(exc)
    else:
        raise AssertionError("Expected ValueError for empty query")
