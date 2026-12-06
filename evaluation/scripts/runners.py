"""Offline evaluation adapters. Security rules stay in the existing agents."""

from app.agents import cicd
from app.agents.synthesis import synthesize
from app.schemas import AgentInput, AgentOutput, PullRequestInput
from app.schemas.review_report import ReviewReport
from app.services.review_service import build_mock_review_report
from app.workflows.graph import build_review_graph


def _dependency_unavailable(_: AgentInput) -> AgentOutput:
    return AgentOutput(agent_name="dependency", findings=[], status="failure",
                       error_message="Real dependency checks/provider interface are unavailable (#15/#33).")


def _release_unavailable(_: AgentInput) -> AgentOutput:
    return AgentOutput(agent_name="release", findings=[], status="failure",
                       error_message="Release checks are outside this evaluation's supported scope.")


def cicd_review(pull_request: PullRequestInput) -> ReviewReport:
    """Use actual intake, CI/CD checks and synthesis; fail unavailable routed agents."""
    graph = build_review_graph(
        agent_nodes={"dependency": _dependency_unavailable, "cicd": cicd.run,
                     "release": _release_unavailable},
        synthesis_node=synthesize,
    )
    report = graph.invoke({"pull_request": pull_request})["report"]
    # Only this non-semantic timestamp is controlled; coverage/findings are intact.
    report.generated_at = pull_request.updated_at
    return report


def mock_review(pull_request: PullRequestInput) -> ReviewReport:
    """Keep the existing content-blind mock baseline explicit."""
    report = build_mock_review_report(pull_request)
    report.generated_at = pull_request.updated_at
    return report


cicd_review.evaluation_metadata = {
    "mode": "real-cicd-subset", "real_agents": ["cicd"],
    "real_check_ids": ["CICD-001", "CICD-002", "CICD-003"], "mocked_agents": [],
    "unavailable_agents": ["dependency", "release"],
    "integration_gaps": ["#15 dependency checks/providers", "#33 combined real-agent adapters"],
    "implementation_revisions": {"cicd": "13949275283983dd2ff13cd06105c809eb24dfcd"},
}
mock_review.evaluation_metadata = {
    "mode": "mock-baseline", "real_agents": [], "real_check_ids": [],
    "mocked_agents": ["dependency"], "unavailable_agents": ["cicd", "release"],
}
