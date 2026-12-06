"""Independent arithmetic, strict diagnostics, dataset boundaries and replay (#34)."""

import importlib
import json
from dataclasses import replace

import pytest

from app.schemas import AgentOutput
from tests.unit.test_evaluation_harness import _copy_dataset, _finding, harness


def test_independent_metric_oracle_including_failed_and_partial_prs():
    safe = next(c for c in harness.load_cases() if c.label == "safe")
    risky = next(c for c in harness.load_cases() if c.label == "risky")
    one = _finding(title="One", line_start=1)
    two = _finding(title="Two", line_start=2)
    three = _finding(title="Three", line_start=3)
    cases = [replace(safe, name="A"), replace(safe, name="B"),
             replace(risky, name="C", expected=[one, two]),
             replace(risky, name="D", expected=[three]), replace(safe, name="E"),
             replace(risky, name="F", expected=[one])]

    def produce(case):
        if case.name == "E":
            raise RuntimeError("failed safe case")
        if case.name == "F":
            raise harness.IncompleteReview(AgentOutput(
                agent_name="cicd", findings=[one], status="partial", error_message="Incomplete input."))
        return {"A": [three], "B": [], "C": [one], "D": []}[case.name]

    results = [harness.evaluate_case(c, produce) for c in cases]
    metrics = harness.compute_metrics(results)
    assert (metrics["true_positives"], metrics["false_positives"], metrics["false_negatives"]) == (1, 1, 2)
    assert (metrics["cases"], metrics["evaluated_cases"], metrics["errors"]) == (6, 4, 2)
    assert (metrics["safe_cases"], metrics["risky_cases"]) == (2, 2)
    assert metrics["precision"] == 1 / 2
    assert metrics["recall"] == 1 / 3
    assert metrics["f1"] == 2 / 5
    assert metrics["false_positive_rate"] == 1 / 2
    assert metrics["pr_miss_rate"] == metrics["false_negative_rate"] == 1 / 2
    assert results[-1].actual == [one]  # Retained for diagnostics, excluded from scores.
    assert results[-1].incomplete_output["status"] == "partial"


@pytest.mark.parametrize("field", ["check_id", "subject", "severity", "requires_human_review"])
def test_detection_match_does_not_hide_wrong_semantic_fields(field):
    case = next(c for c in harness.load_cases() if c.label == "risky")
    expected = _finding()
    actual = expected.model_copy(deep=True)
    if field == "subject":
        actual.subject.key = "wrong-subject"
    else:
        setattr(actual, field, {"check_id": "wrong-check", "severity": "critical",
                                "requires_human_review": True}[field])
    case = replace(case, expected=[expected], score_human_review=True)
    result = harness.evaluate_case(case, lambda _: [actual])
    assert result.passed  # Historical exact detection matching is unchanged.
    assert not result.semantic_passed
    assert [d["field"] for d in result.diagnostics] == [field]
    metrics = harness.compute_metrics([result])
    assert metrics["true_positives"] == 1 and metrics["passed"] == 1
    assert metrics["semantic_passed"] == 0
    text = harness.format_report([result], metrics)
    assert "MISMATCH" in text and field in text


def test_location_match_reports_evidence_range_shape_difference():
    case = next(c for c in harness.load_cases() if c.label == "risky")
    expected = _finding(line_start=10)
    actual = _finding(line_start=10, line_end=10)
    result = harness.evaluate_case(replace(case, expected=[expected]), lambda _: [actual], matching_mode="location")
    assert result.passed and not result.semantic_passed
    assert [d["field"] for d in result.diagnostics] == ["evidence"]


def test_placeholder_review_exclusion_remains_independent():
    case = next(c for c in harness.load_cases() if c.label == "risky")
    expected = _finding()
    actual = expected.model_copy(update={"requires_human_review": True})
    result = harness.evaluate_case(replace(case, expected=[expected], score_human_review=False), lambda _: [actual])
    assert result.semantic_passed
    assert harness.compute_metrics([result])["human_review_agreement"] is None


def test_irrelevant_actual_findings_still_count_as_a_complete_pr_miss():
    case = next(c for c in harness.load_cases() if c.label == "risky")
    result = harness.evaluate_case(replace(case, expected=[_finding(title="Expected")]),
                                   lambda _: [_finding(title="Unrelated")])
    assert result.actual and not result.match.matched
    assert harness.compute_metrics([result])["pr_miss_rate"] == 1


def test_threshold_excludes_risky_case_with_no_remaining_expected_findings():
    case = next(c for c in harness.load_cases() if c.label == "risky")
    result = harness.evaluate_case(replace(case, expected=[_finding(severity="low")]),
                                   lambda _: [_finding(severity="low")], min_severity="high")
    metrics = harness.compute_metrics([result])
    assert metrics["evaluated_cases"] == 1 and metrics["risky_cases"] == 0
    assert metrics["pr_miss_rate"] is None


@pytest.mark.parametrize("output", [
    {"findings": [], "status": "unknown"},
    {"findings": [], "agents_failed": []},
    {"findings": [], "unexpected_envelope": True},
    {"findings": [], "agent_name": "cicd", "status": "success", "agents_failed": ["dependency"]},
    {"findings": [], "agent_name": "cicd", "status": "partial", "error_message": " "},
    {"findings": [_finding().model_dump()], "agent_name": "dependency", "status": "success"},
])
def test_malformed_output_cannot_become_a_clean_success(output):
    with pytest.raises(harness.EvaluationError):
        harness.findings_from_output(output)


def test_partial_and_failed_agent_envelopes_preserve_details():
    for status in ("partial", "failure"):
        output = AgentOutput(agent_name="cicd", findings=[], status=status, error_message="Missing workflow patch.")
        with pytest.raises(harness.IncompleteReview, match="Missing workflow patch"):
            harness.findings_from_output(output.model_dump(mode="json"))


@pytest.mark.parametrize("problem", ["invalid-json", "invalid-schema", "orphan", "duplicate-name",
                                     "label", "fixture-path", "check-id", "subject", "span", "no-patch"])
def test_dataset_validation_errors_are_not_successful_cases(tmp_path, problem):
    dataset = _copy_dataset(tmp_path)
    fixture = dataset / "fixtures/risky/cicd-write-all-permissions.json"
    expected_path = dataset / "expected-findings/cicd-write-all-permissions.json"
    expected = json.loads(expected_path.read_text())
    if problem == "invalid-json":
        fixture.write_text("{")
    elif problem == "invalid-schema":
        fixture.write_text('{"pr_number": 0}')
    elif problem == "orphan":
        (dataset / "expected-findings/orphan.json").write_text('{}')
    elif problem == "duplicate-name":
        (dataset / "fixtures/safe" / fixture.name).write_bytes(fixture.read_bytes())
    elif problem == "no-patch":
        payload = json.loads(fixture.read_text())
        payload["files_changed"][0]["patch"] = None
        fixture.write_text(json.dumps(payload))
    else:
        if problem == "label":
            expected["label"] = "safe"
        elif problem == "fixture-path":
            expected["fixture"] = "risky/wrong.json"
        elif problem == "check-id":
            expected["findings"][0]["check_id"] = " "
        elif problem == "subject":
            expected["findings"][0]["subject"]["file_path"] = "not-changed.yml"
        elif problem == "span":
            expected["findings"][0]["evidence"][0]["line_end"] = 999
        expected_path.write_text(json.dumps(expected))
    with pytest.raises(harness.EvaluationError):
        harness.load_cases(dataset)


def test_evidence_cannot_span_a_gap_between_hunks():
    case = next(c for c in harness.load_cases() if c.name == "cicd-write-all-permissions")
    pr = case.pull_request.model_copy(deep=True)
    pr.files_changed[0].patch = "@@ -1 +1 @@\n+on: push\n@@ -10 +10 @@\n+permissions: write-all"
    finding = _finding(file_path=pr.files_changed[0].path, line_start=1, line_end=10)
    assert harness.check_evidence_locations(replace(case, pull_request=pr, expected=[finding]))


def test_empty_selection_and_failed_import_are_configuration_errors(tmp_path):
    assert harness.main(["--case-pattern", "nothing-matches", "--json-out", str(tmp_path / "none.json")]) == 2
    assert not (tmp_path / "none.json").exists()
    assert harness.main(["--runner", "module_that_does_not_exist:review"]) == 2


def test_real_outputs_replay_status_and_reproduce_case_level_results(tmp_path):
    out = tmp_path / "results.json"
    repeat = tmp_path / "repeat.json"
    replay = tmp_path / "replay.json"
    saved = tmp_path / "actual"
    patterns = ["--case-pattern", "cicd-write-all-permissions", "--case-pattern", "cicd-third-party-action-sha-bump"]
    options = ["--runner", "runners:cicd_review", *patterns, "--save-actual-dir", str(saved)]
    assert harness.main([*options, "--json-out", str(out)]) == 1  # One partial report.
    assert harness.main([*options, "--json-out", str(repeat)]) == 1
    first = json.loads(out.read_text())
    assert json.loads(repeat.read_text()) == first
    assert first["metrics"]["cases"] == 2 and first["metrics"]["evaluated_cases"] == 1
    assert first["provenance"]["implementation"]["real_check_ids"] == ["CICD-001", "CICD-002", "CICD-003"]
    assert len(first["provenance"]["dataset_sha256"]) == 64
    assert first["provenance"]["excluded_cases"]
    report = json.loads((saved / "cicd-third-party-action-sha-bump.json").read_text())
    assert report["agents_partial"] == ["cicd"]
    assert harness.main(["--actual-dir", str(saved), *patterns, "--json-out", str(replay)]) == 1
    replayed = json.loads(replay.read_text())
    assert replayed["metrics"] == first["metrics"] and replayed["cases"] == first["cases"]


@pytest.mark.parametrize("contents", ["{", '{"status":"unknown","findings":[]}', '[{"title":"incomplete"}]'])
def test_invalid_saved_outputs_are_per_case_errors(tmp_path, contents):
    case = next(c for c in harness.load_cases() if c.label == "safe")
    (tmp_path / f"{case.name}.json").write_text(contents)
    result = harness.evaluate_case(case, harness.actual_from_dir(tmp_path))
    assert result.error
    assert harness.compute_metrics([result])["evaluated_cases"] == 0


def test_actual_outputs_cannot_overwrite_annotations():
    with pytest.raises(SystemExit):
        harness.parse_args(["--save-actual-dir", str(harness.EVALUATION_DIR / "expected-findings")])


def test_reproduction_runs_real_checks_twice_and_replays_saved_coverage(tmp_path):
    reproduce = importlib.import_module("reproduce")
    summary = reproduce.reproduce(tmp_path)
    assert summary["saved_output_replay"]
    assert all(run["equivalent_runs"] for run in summary["runs"].values())
    assert summary["runs"]["real-cicd"]["metrics"]["errors"] == 1
    mixed = json.loads((tmp_path / "actual/mixed-cicd-risk.json").read_text())
    assert mixed["agents_failed"] == ["dependency"]
    assert [f["check_id"] for f in mixed["findings"]] == ["CICD-003"]
