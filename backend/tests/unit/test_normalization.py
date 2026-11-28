import pytest
from pydantic import ValidationError

from app.github.normalization import (
    normalize_files,
    normalize_pull_request,
    normalize_repository,
)


def test_normalize_repository():
    raw_repo = {
        "owner": {"login": "DSC-McMaster-U"},
        "name": "sentinel",
        "full_name": "DSC-McMaster-U/sentinel",
        "html_url": "https://github.com/DSC-McMaster-U/sentinel",
        "default_branch": "main",
    }

    repository = normalize_repository(raw_repo)

    assert repository.owner == "DSC-McMaster-U"
    assert repository.name == "sentinel"
    assert repository.full_name == "DSC-McMaster-U/sentinel"
    assert str(repository.url) == (
        "https://github.com/DSC-McMaster-U/sentinel"
    )
    assert repository.default_branch == "main"


@pytest.fixture
def github_payloads():
    return (
        {
            "owner": {"login": "DSC-McMaster-U"},
            "name": "sentinel",
            "full_name": "DSC-McMaster-U/sentinel",
            "html_url": "https://github.com/DSC-McMaster-U/sentinel",
            "default_branch": "main",
        },
        {
            "number": 42,
            "title": "Update dependencies",
            "body": "Update the manifest",
            "user": {"login": "contributor"},
            "base": {"ref": "main", "sha": "base123"},
            "head": {"ref": "update", "sha": "head456"},
            "html_url": "https://github.com/DSC-McMaster-U/sentinel/pull/42",
            "created_at": "2026-11-10T12:00:00Z",
            "updated_at": "2026-11-11T12:00:00Z",
        },
    )


def test_normalize_pull_request_metadata(github_payloads):
    repo, pr = github_payloads
    raw_files = [
        {
            "filename": "package.json",
            "status": "modified",
            "additions": 2,
            "deletions": 1,
            "patch": "@@ diff @@",
        },
        {
            "filename": "new.py",
            "previous_filename": "old.py",
            "status": "renamed",
            "additions": 0,
            "deletions": 0,
        },
    ]
    result = normalize_pull_request(repo, pr, raw_files)

    assert result.repository == normalize_repository(repo)
    assert result.pr_number == 42
    assert result.title == pr["title"]
    assert result.description == pr["body"]
    assert result.author == "contributor"
    assert (result.base_branch, result.base_sha) == ("main", "base123")
    assert (result.head_branch, result.head_sha) == ("update", "head456")
    assert str(result.url) == pr["html_url"]
    assert result.created_at.isoformat() == "2026-11-10T12:00:00+00:00"
    assert result.updated_at.isoformat() == "2026-11-11T12:00:00+00:00"
    assert result.files_changed == normalize_files(raw_files)


@pytest.mark.parametrize(
    "status", ["added", "modified", "removed", "renamed", "copied", "changed", "unchanged"]
)
def test_normalize_pull_request_files(status):
    raw_file = {
        "filename": "new.py", "status": status, "additions": 2, "deletions": 1,
        "previous_filename": "old.py", "patch": "@@ diff @@",
    }
    files = normalize_files([raw_file])

    assert len(files) == 1
    assert files[0].path == "new.py"
    assert files[0].status == status
    assert files[0].additions == 2
    assert files[0].deletions == 1
    assert files[0].previous_path == "old.py"
    assert files[0].patch == "@@ diff @@"


def test_optional_file_fields_and_null_description(github_payloads):
    repo, pr = github_payloads
    pr["body"] = None
    file = {"filename": "image.png", "status": "added", "additions": 0, "deletions": 0}
    result = normalize_pull_request(repo, pr, [file])
    assert result.description is None
    assert result.files_changed[0].patch is None
    assert result.files_changed[0].previous_path is None


def test_missing_required_pr_field(github_payloads):
    repo, pr = github_payloads
    del pr["head"]
    with pytest.raises(KeyError, match="head"):
        normalize_pull_request(repo, pr, [])


def test_renamed_file_requires_previous_path(github_payloads):
    repo, pr = github_payloads
    file = {"filename": "new.py", "status": "renamed", "additions": 0, "deletions": 0}
    with pytest.raises(ValidationError, match="previous_path"):
        normalize_pull_request(repo, pr, [file])
