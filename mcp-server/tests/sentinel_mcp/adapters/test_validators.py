import pytest

from sentinel_mcp.adapters import GitHubInvalidInputError
from sentinel_mcp.adapters.validators import (
    validate_expected_file_count,
    validate_path,
    validate_pull_number,
    validate_ref,
    validate_repo,
)


@pytest.mark.parametrize(
    ("repository", "expected"),
    [
        ("owner/repo", "owner/repo"),
        ("  DSC-McMaster-U/sentinel  ", "DSC-McMaster-U/sentinel"),
    ],
)
def test_validate_repo_accepts_and_strips_valid_repository(repository, expected):
    assert validate_repo(repository) == expected


@pytest.mark.parametrize(
    "bad_repository",
    ["", "   ", "abc", "owner/", "/repo", "/", "a/b/c", "../repo", "owner/..", "owner/my repo"],
)
def test_validate_repo_rejects_improper_repository(bad_repository):
    with pytest.raises(GitHubInvalidInputError, match="owner/repo"):
        validate_repo(bad_repository)


@pytest.mark.parametrize("pull_number", [1, 42])
def test_validate_pull_number_accepts_positive_integers(pull_number):
    assert validate_pull_number(pull_number) == pull_number


@pytest.mark.parametrize("bad_pull_number", [0, -1, -100, True, False, "5"])
def test_validate_pull_number_rejects_non_positive_pull_number(bad_pull_number):
    with pytest.raises(GitHubInvalidInputError, match="pull_number"):
        validate_pull_number(bad_pull_number)


@pytest.mark.parametrize("count", [0, 1, 3000])
def test_validate_expected_file_count_accepts_non_negative_integers(count):
    assert validate_expected_file_count(count) == count


@pytest.mark.parametrize("bad_count", [-1, -100, True, False, "5"])
def test_validate_expected_file_count_rejects_invalid_values(bad_count):
    with pytest.raises(GitHubInvalidInputError, match="expected_file_count"):
        validate_expected_file_count(bad_count)


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        (None, None),
        ("", None),
        ("main", "main"),
        ("  abc123def  ", "abc123def"),
        ("feat/14#test", "feat/14#test"),
        ("v1.0.0", "v1.0.0"),
        ("release/1.2.3", "release/1.2.3"),
    ],
)
def test_validate_ref_accepts_valid_refs(ref, expected):
    assert validate_ref(ref) == expected


@pytest.mark.parametrize(
    "bad_ref",
    [".", "..", " . ", " .. ", "./main", "main/..", "a/./b", "   ", "main branch"],
)
def test_validate_ref_rejects_invalid_refs(bad_ref):
    with pytest.raises(GitHubInvalidInputError, match="ref"):
        validate_ref(bad_ref)


@pytest.mark.parametrize(
    "path",
    ["", "README.md", ".github/workflows/ci.yml", "a/b/c.txt", "..github/ci.yml"],
)
def test_validate_path_accepts_normal_paths(path):
    assert validate_path(path) == path


@pytest.mark.parametrize(
    "bad_path",
    [
        "/etc/passwd",
        "/README.md",
        "..",
        "../secrets.env",
        "a/../../secrets.env",
        ".github/../../../etc/passwd",
        "./ci.yml",
    ],
)
def test_validate_path_rejects_traversal(bad_path):
    with pytest.raises(GitHubInvalidInputError, match="path"):
        validate_path(bad_path)
