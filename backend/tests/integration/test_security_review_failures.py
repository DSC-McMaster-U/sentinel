"""Actual checker failures and explicit graph/evaluator boundaries (#33 is separate)."""

import pytest

from app.agents import cicd
from app.agents.synthesis import synthesize
from app.schemas import AgentOutput
from app.workflows.graph import build_review_graph, classify_files


@pytest.mark.parametrize("patch", [None, "@@ -0,0 +1,5 @@\n+on: push",
                                   "@@ -0,0 +1,1 @@\n+jobs: [", "invalid diff"])
def test_bad_workflow_keeps_valid_other_file_findings(cases, runners, evaluation, patch):
    case = cases["cicd-job-permissions-write-risky"]
    pr = case.pull_request.model_copy(deep=True)
    bad = pr.files_changed[0].model_copy(update={"path": ".github/workflows/bad.yml", "patch": patch})
    pr.files_changed.append(bad)
    prepared = classify_files({"pull_request": pr})["agent_inputs"]["cicd"]
    output = cicd.run(prepared)
    assert output.status == "partial" and "bad.yml" in output.error_message
    report = runners.cicd_review(pr)
    assert report.agents_partial == ["cicd"]
    assert report.requires_human_review
    assert [f.check_id for f in report.findings] == ["CICD-001"]
    with pytest.raises(evaluation.IncompleteReview) as error:
        evaluation.findings_from_output(report)
    assert error.value.output.findings == report.findings


def test_missing_only_patch_is_failure_not_verified_safe(cases, runners):
    pr = cases["cicd-job-permissions-read-safe"].pull_request.model_copy(deep=True)
    pr.files_changed[0].patch = None
    report = runners.cicd_review(pr)
    assert report.agents_failed == ["cicd"]
    assert report.findings == []
    assert report.requires_human_review


def test_empty_findings_in_fragment_remain_partial(cases, runners, evaluation):
    case = cases["cicd-third-party-action-sha-bump"]
    report = runners.cicd_review(case.pull_request)
    assert report.findings == [] and report.agents_partial == ["cicd"]
    result = evaluation.evaluate_case(case, evaluation.actual_from_runner(runners.cicd_review))
    assert result.error and not result.passed
    metrics = evaluation.compute_metrics([result])
    assert metrics["evaluated_cases"] == 0 and metrics["false_positive_rate"] is None


@pytest.mark.parametrize("status", ["failure", "partial"])
def test_synthesis_coverage_for_controlled_dependency_status(cases, status):
    pr = cases["mixed-cicd-risk"].pull_request

    def dependency_double(_):
        return AgentOutput(agent_name="dependency", findings=[], status=status,
                           error_message="Controlled infrastructure failure, not a real dependency check.")

    def unused(_):
        pytest.fail("Release must not run")

    graph = build_review_graph(agent_nodes={"dependency": dependency_double, "cicd": cicd.run,
                                          "release": unused}, synthesis_node=synthesize)
    report = graph.invoke({"pull_request": pr})["report"]
    assert getattr(report, "agents_failed" if status == "failure" else "agents_partial") == ["dependency"]
    assert [f.check_id for f in report.findings] == ["CICD-003"]
    assert report.requires_human_review


@pytest.mark.parametrize("wrong_name", [False, True])
def test_graph_exceptions_propagate_but_evaluator_records_each_case(cases, evaluation, wrong_name):
    case = cases["mixed-cicd-risk"]

    def broken(_):
        if wrong_name:
            return AgentOutput(agent_name="wrong", findings=[], status="success")
        raise RuntimeError("Controlled node crash")

    graph = build_review_graph(agent_nodes={"dependency": broken, "cicd": cicd.run,
                                          "release": broken}, synthesis_node=synthesize)

    def review(pr):
        return graph.invoke({"pull_request": pr})["report"]

    with pytest.raises(ValueError if wrong_name else RuntimeError):
        review(case.pull_request)
    result = evaluation.evaluate_case(case, evaluation.actual_from_runner(review))
    assert result.error
    assert evaluation.compute_metrics([result])["errors"] == 1


def test_malformed_manifest_is_unavailable_without_inventing_dependency_results(cases, runners):
    pr = cases["mixed-safe"].pull_request.model_copy(deep=True)
    pr.files_changed[0].patch = "@@ -0,0 +1,1 @@\n+{broken"
    report = runners.cicd_review(pr)
    assert report.agents_failed == ["dependency"]
    assert not report.findings
    assert report.requires_human_review
