"""Real CI/CD checks through intake and synthesis; dependency gaps stay explicit."""

import json

import pytest

from app.agents import cicd
from app.agents.synthesis import synthesize
from app.schemas import AgentOutput, Evidence, FindingSubject, SecurityFinding
from app.workflows.graph import build_review_graph, classify_files


@pytest.mark.parametrize("name", ["cicd-multifile-pinned-safe", "cicd-multifile-mutable-risky"])
def test_multiple_workflows_and_jobs_keep_distinct_findings(cases, runners, evaluation, name):
    case = cases[name]
    report = runners.cicd_review(case.pull_request)
    assert report.agents_run == ["cicd"]
    assert not report.agents_failed and not report.agents_partial
    matched = evaluation.match_findings(case.expected, report.findings)
    assert len(matched.matched) == len(case.expected)
    assert not matched.missed and not matched.unexpected
    assert evaluation.semantic_diagnostics(matched, True) == []
    assert len({f.id for f in report.findings}) == len(report.findings)
    assert all(e.file_path.startswith(".github/workflows/") for f in report.findings for e in f.evidence)
    if case.label == "risky":
        assert len(report.findings) == 4
        assert {f.subject.file_path for f in report.findings} == {
            ".github/workflows/ci.yml", ".github/workflows/deploy.yaml"}


@pytest.mark.parametrize("name", ["mixed-safe", "mixed-dependency-risk", "mixed-cicd-risk", "mixed-both-risk"])
def test_mixed_pr_routing_and_real_cicd_findings(cases, runners, evaluation, name):
    case = cases[name]
    before = case.pull_request.model_dump()
    inputs = classify_files({"pull_request": case.pull_request})["agent_inputs"]
    assert {f.path for f in inputs["dependency"].changed_files} == {"package.json", "package-lock.json"}
    assert [f.path for f in inputs["cicd"].changed_files] == [".github/workflows/comment.yml"]
    assert set(inputs) == {"dependency", "cicd"}
    report = runners.cicd_review(case.pull_request)
    assert set(report.agents_run) == {"dependency", "cicd"}
    assert report.agents_failed == ["dependency"]  # Not a successfully reviewed dependency.
    assert report.requires_human_review
    expected_cicd = [f for f in case.expected if f.agent == "cicd"]
    match = evaluation.match_findings(expected_cicd, report.findings)
    assert len(match.matched) == len(expected_cicd)
    assert not match.missed and not match.unexpected
    assert evaluation.semantic_diagnostics(match, True) == []
    assert report.repo_url == str(case.pull_request.repository.url)
    assert report.pr_number == case.pull_request.pr_number
    assert report.commit_sha == case.pull_request.head_sha
    assert case.pull_request.model_dump() == before


def test_repeated_runs_do_not_leak_state_between_prs(cases, runners):
    risky = cases["cicd-multifile-mutable-risky"].pull_request
    safe = cases["cicd-multifile-pinned-safe"].pull_request
    first = runners.cicd_review(risky).model_dump(mode="json")
    assert runners.cicd_review(safe).findings == []
    assert runners.cicd_review(risky).model_dump(mode="json") == first


def test_test_double_dependency_and_real_cicd_coexist_and_deduplicate(cases):
    """Orchestration-only coverage: this is deliberately not a dependency detector."""
    pr = cases["mixed-both-risk"].pull_request
    seen = {}

    def dependency_double(agent_input):
        seen["dependency"] = [f.path for f in agent_input.changed_files]
        finding = SecurityFinding(
            agent="dependency", check_id="test.dependency", subject=FindingSubject(
                file_path="package-lock.json", key="test-only"), title="Test-only dependency result",
            description="Injected to verify graph synthesis, not security detection.", severity="critical",
            recommendation="Test-only result.", evidence=[Evidence(
                file_path="package-lock.json", line_start=7, observation="Test input version location.")],
            confidence=1, uncertainty=["Test double."], requires_human_review=True,
        )
        return AgentOutput(agent_name="dependency", findings=[finding, finding], status="success")

    def cicd_node(agent_input):
        seen["cicd"] = [f.path for f in agent_input.changed_files]
        return cicd.run(agent_input)

    def unused_release(_):
        pytest.fail("Release must not be routed")

    graph = build_review_graph(agent_nodes={"dependency": dependency_double, "cicd": cicd_node,
                                          "release": unused_release}, synthesis_node=synthesize)
    report = graph.invoke({"pull_request": pr})["report"]
    assert seen == {"dependency": ["package.json", "package-lock.json"],
                    "cicd": [".github/workflows/comment.yml"]}
    assert [f.check_id for f in report.findings] == ["test.dependency", "CICD-003"]
    assert [f.severity for f in report.findings] == ["critical", "high"]
    assert report.requires_human_review
    assert not report.agents_failed and not report.agents_partial


def test_release_is_unavailable_in_real_evaluation_instead_of_mocked(cases, runners):
    report = runners.cicd_review(cases["release-dockerfile-latest-and-curl-bash"].pull_request)
    assert report.agents_failed == ["release"]
    assert report.findings == []
    assert report.requires_human_review


def test_dependency_boundary_uses_lock_version_without_answer_metadata(cases):
    safe = cases["dep-lockfile-range-safe"]
    risky = cases["dep-lockfile-range-risky"]
    assert safe.pull_request.title == risky.pull_request.title
    assert safe.pull_request.description == risky.pull_request.description
    assert safe.pull_request.head_branch == risky.pull_request.head_branch
    assert safe.pull_request.files_changed[0].patch == risky.pull_request.files_changed[0].patch
    for case, version in ((safe, "4.2.4"), (risky, "4.2.3")):
        lock = case.pull_request.files_changed[1]
        head = "\n".join(line[1:] for line in lock.patch.splitlines()[1:])
        assert json.loads(head)["packages"]["node_modules/fast-xml-parser"]["version"] == version
    finding, = risky.expected
    assert finding.check_id == "DEP-003"
    assert finding.subject.file_path == "package-lock.json"
    assert finding.evidence[0].line_start == 7
