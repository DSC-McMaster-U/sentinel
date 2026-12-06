"""Exercise the HTTP API, real LangGraph workflow, agents, and synthesis (#9)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.review_report import ReviewReport


@pytest.fixture
def sample_pr() -> dict:
    path = Path(__file__).parent / "fixtures" / "sample_pr.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_sample_pr_runs_complete_workflow(sample_pr: dict) -> None:
    with TestClient(app) as client:
        response = client.post("/reviews", json=sample_pr)

    assert response.status_code == 200
    report = ReviewReport.model_validate(response.json())
    assert report.pr_number == sample_pr["pr_number"]
    assert report.repo_url == sample_pr["repository"]["url"]
    assert report.commit_sha == sample_pr["head_sha"]
    assert set(report.agents_run) == {"dependency", "cicd", "release"}
    assert report.agents_failed == report.agents_partial == []
    assert not report.requires_human_review
    expected = {
        ("dependency", "package.json"),
        ("dependency", "web/package.json"),
        ("cicd", ".github/workflows/ci.yml"),
        ("release", "Dockerfile"),
    }
    assert len(report.findings) == len(expected)
    assert {(f.agent, f.subject.file_path) for f in report.findings} == expected
    assert len({f.id for f in report.findings}) == len(expected)
    for finding in report.findings:
        assert finding.check_id == f"mock.{finding.agent}.file-changed"
        assert finding.evidence[0].file_path == finding.subject.file_path
        assert finding.severity == "low"
        assert finding.confidence == 0.0


def test_successive_http_reviews_do_not_retain_findings(sample_pr: dict) -> None:
    with TestClient(app) as client:
        first = client.post("/reviews", json=sample_pr)
        assert first.status_code == 200
        assert len(first.json()["findings"]) == 4

        sample_pr["files_changed"] = [sample_pr["files_changed"][-1]]  # README.md
        sample_pr["head_sha"] = "later789"
        response = client.post("/reviews", json=sample_pr)

    assert response.status_code == 200
    report = ReviewReport.model_validate(response.json())
    assert report.commit_sha == "later789"
    assert report.findings == []
    assert report.agents_run == []


def test_invalid_pr_is_rejected_by_http_api(sample_pr: dict) -> None:
    del sample_pr["pr_number"]
    with TestClient(app) as client:
        response = client.post("/reviews", json=sample_pr)

    assert response.status_code == 422
    assert any(
        error["loc"] == ["body", "pr_number"] and error["type"] == "missing"
        for error in response.json()["detail"]
    )
