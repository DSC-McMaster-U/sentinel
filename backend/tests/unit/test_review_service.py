"""Service-level review tests using the real graph, agents, and synthesis."""

import pytest

from app.schemas import ChangedFile, PullRequestInput
from app.schemas.review_report import ReviewReport
from app.services.review_service import build_review_report


@pytest.fixture
def sample_pr() -> PullRequestInput:
    manifest_patches = {
        "package.json": (
            '@@ -1,5 +1,5 @@\n {\n   "devDependencies": {\n'
            '-    "cross-env": "*"\n+    "crossenv": "*"\n   }\n }\n'
        ),
        "web/package.json": (
            '@@ -1,5 +1,5 @@\n {\n   "dependencies": {\n'
            '-    "lodash": "4.17.20"\n+    "lodash": "4.17.21"\n   }\n }\n'
        ),
        ".github/workflows/ci.yml": (
            "@@ -0,0 +1,8 @@\n+name: CI\n+on: pull_request\n+permissions: write-all\n"
            "+jobs:\n+  build:\n+    runs-on: ubuntu-latest\n+    steps:\n+      - run: npm test"
        ),
    }
    return PullRequestInput.model_validate(
        {
            "repository": {
                "owner": "example",
                "name": "sentinel",
                "full_name": "example/sentinel",
                "url": "https://github.com/example/sentinel",
                "default_branch": "main",
            },
            "pr_number": 42,
            "title": "Update dependencies and build configuration",
            "author": "contributor",
            "base_branch": "main",
            "head_branch": "update-build",
            "base_sha": "base123",
            "head_sha": "head456",
            "url": "https://github.com/example/sentinel/pull/42",
            "created_at": "2026-11-17T12:00:00Z",
            "updated_at": "2026-11-17T12:00:00Z",
            "files_changed": [
                {
                    "path": path,
                    "status": "added" if path.endswith("ci.yml") else "modified",
                    "additions": 8 if path.endswith("ci.yml") else 1,
                    "deletions": 0 if path.endswith("ci.yml") else 1,
                    "patch": manifest_patches.get(path),
                }
                for path in (
                    "package.json",
                    "web/package.json",
                    ".github/workflows/ci.yml",
                    "Dockerfile",
                    "README.md",
                )
            ],
        }
    )


def test_review_report_contains_routed_findings_and_pr_metadata(
    sample_pr: PullRequestInput,
) -> None:
    report = build_review_report(sample_pr)

    assert isinstance(report, ReviewReport)
    assert report.pr_number == sample_pr.pr_number
    assert report.repo_url == str(sample_pr.repository.url)
    assert report.commit_sha == sample_pr.head_sha
    assert set(report.agents_run) == {"dependency", "cicd", "release"}
    assert report.agents_failed == []
    assert report.agents_partial == []
    assert report.requires_human_review
    assert len(report.findings) == 3
    assert {(finding.agent, finding.subject.file_path) for finding in report.findings} == {
        ("dependency", "package.json"),
        ("cicd", ".github/workflows/ci.yml"),
        ("release", "Dockerfile"),
    }
    assert len({finding.id for finding in report.findings}) == 3
    assert ReviewReport.model_validate_json(report.model_dump_json()) == report


@pytest.mark.parametrize(
    "files",
    [
        [],
        [ChangedFile(path="README.md", status="modified", additions=1, deletions=0)],
        [ChangedFile(path="package.json", status="unchanged", additions=0, deletions=0)],
    ],
    ids=["empty-pr", "unrelated-file", "unchanged-manifest"],
)
def test_review_report_handles_no_selected_agents(
    sample_pr: PullRequestInput, files: list[ChangedFile]
) -> None:
    sample_pr.files_changed = files

    report = build_review_report(sample_pr)

    assert report.findings == []
    assert report.agents_run == []
    assert report.agents_failed == []
    assert report.agents_partial == []
    assert report.commit_sha == sample_pr.head_sha
    assert not report.requires_human_review


def test_review_report_keeps_successive_reviews_independent(
    sample_pr: PullRequestInput,
) -> None:
    first = build_review_report(sample_pr)
    later_pr = PullRequestInput.model_validate(
        {
            **sample_pr.model_dump(),
            "repository": {
                "owner": "another",
                "name": "project",
                "full_name": "another/project",
                "url": "https://github.com/another/project",
                "default_branch": "main",
            },
            "pr_number": 7,
            "url": "https://github.com/another/project/pull/7",
            "head_sha": "later789",
            "files_changed": [
                {"path": ".dockerignore", "status": "added", "additions": 1, "deletions": 0}
            ],
        }
    )

    later = build_review_report(later_pr)

    assert later.pr_number == 7
    assert later.repo_url == "https://github.com/another/project"
    assert later.commit_sha == "later789"
    assert later.agents_run == ["release"]
    assert len(later.findings) == 1
    assert later.findings[0].subject.file_path == ".dockerignore"
    assert first.pr_number == 42
    assert first.commit_sha == "head456"
    assert len(first.findings) == 3
