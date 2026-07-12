import json

from src.core.skill_judge import (
    extract_json_object,
    grade_with_judge,
    render_rubric_prompt,
)


class ScriptedJudgeProvider:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def complete(self, prompt: str):
        self.prompts.append(prompt)
        return self.responses.pop(0)


def test_grade_with_judge_parses_strict_json_with_surrounding_text():
    response = (
        "Here is my grading:\n"
        + json.dumps(
            {
                "assertion_results": [
                    {
                        "text": "mentions the revenue skill",
                        "passed": True,
                        "evidence": "output says 'per the revenue skill'",
                    }
                ]
            }
        )
        + "\nDone."
    )
    provider = ScriptedJudgeProvider([response])

    results, prompt, raw = grade_with_judge(
        provider, ["mentions the revenue skill"], "per the revenue skill: up 5%"
    )

    assert len(results) == 1
    assert results[0].passed is True
    assert "per the revenue skill" in results[0].evidence
    assert "Require concrete evidence" in prompt
    assert raw == response


def test_grade_with_judge_retries_once_then_fails_closed():
    provider = ScriptedJudgeProvider(["not json at all", "still not json"])

    results, _prompt, _raw = grade_with_judge(
        provider, ["assertion a", "assertion b"], "some output"
    )

    assert len(provider.prompts) == 2
    assert "Previous response was not parseable JSON" in provider.prompts[1]
    assert all(result.passed is False for result in results)
    assert all("unparseable" in result.evidence for result in results)


def test_grade_with_judge_fails_omitted_assertions():
    response = json.dumps(
        {"assertion_results": [{"text": "first", "passed": True, "evidence": "quoted"}]}
    )
    provider = ScriptedJudgeProvider([response])

    results, _prompt, _raw = grade_with_judge(provider, ["first", "second"], "output")

    assert results[0].passed is True
    assert results[1].passed is False
    assert results[1].evidence == "judge omitted this assertion result"


def test_judge_pass_without_evidence_gets_placeholder_evidence():
    response = json.dumps(
        {"assertion_results": [{"text": "first", "passed": True, "evidence": ""}]}
    )
    provider = ScriptedJudgeProvider([response])

    results, _prompt, _raw = grade_with_judge(provider, ["first"], "output")

    assert results[0].passed is True
    assert results[0].evidence == "judge did not provide concrete evidence"


def test_extract_json_object_finds_embedded_object():
    assert extract_json_object('noise {"a": 1} trailing') == '{"a": 1}'
    assert extract_json_object('{"a": 1}') == '{"a": 1}'


def test_render_rubric_prompt_includes_assertions_and_output():
    prompt = render_rubric_prompt(["must mention Q3"], "Q3 revenue rose")

    assert "must mention Q3" in prompt
    assert "Q3 revenue rose" in prompt
    assert "STRICT JSON" in prompt
