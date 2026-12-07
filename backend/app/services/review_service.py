"""Run pull request reviews and retain the original mock demo entry point."""

from app.agents import cicd, dependency, release
from app.agents.synthesis import synthesize
from app.schemas import (
    AgentOutput,
    Evidence,
    FindingSubject,
    PullRequestInput,
    SecurityFinding,
)
from app.schemas.review_report import ReviewReport, combine_findings
from app.workflows.graph import build_review_graph

_review_graph = build_review_graph(
    agent_nodes={
        "dependency": dependency.run,
        "cicd": cicd.run,
        "release": release.run,
    },
    synthesis_node=synthesize,
)


def build_review_report(pull_request: PullRequestInput) -> ReviewReport:
    """Run the workflow and return its synthesized report for the PR's head commit.

    The graph has no checkpointer, so each invocation uses fresh review state.
    Workflow exceptions and invalid reports propagate to the caller.
    """
    result = _review_graph.invoke({"pull_request": pull_request})
    return ReviewReport.model_validate(result["report"])


def build_mock_review_report(pull_request: PullRequestInput) -> ReviewReport:
    """Build a mock review report for the submitted PR's head commit.

    For issue #3, a change to the root package.json produces a sample finding.
    The mock uses the submitted file path and does not inspect the diff.

    Retained for existing API and evaluation callers. Use build_review_report
    to run the LangGraph workflow with the placeholder agents and synthesis.
    """

    outputs: list[AgentOutput] = []
    manifest = None

    for file in pull_request.files_changed:
        if file.path == "package.json":
            manifest = file
            break

    if manifest is not None:
        finding = SecurityFinding(
            agent="dependency",
            check_id="mock.manifest-changed",
            subject=FindingSubject(file_path=manifest.path, key="manifest"),
            title="Mock finding: dependency manifest changed",
            description="This sample finding shows how Sentinel reports a dependency change.",
            severity="low",
            recommendation="Review the dependency changes before merging.",
            evidence=[
                Evidence(
                    file_path=manifest.path,
                    line_start=1,  # Placeholder required by the Evidence schema.
                    observation="The submitted PR lists package.json as a changed file.",
                )
            ],
            confidence=0.0,
            uncertainty=["This mock review does not inspect the file contents."],
            requires_human_review=False,
        )
        outputs.append(
            AgentOutput(
                agent_name="dependency",
                findings=[finding],
                status="success",
            )
        )

    return combine_findings(
        outputs,
        pr_number=pull_request.pr_number,
        repo_url=str(pull_request.repository.url),
        commit_sha=pull_request.head_sha,
    )
