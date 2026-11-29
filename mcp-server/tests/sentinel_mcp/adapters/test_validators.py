import pytest
from sentinel_mcp.adapters import GitHubInvalidInputError
from sentinel_mcp.adapters.validators import validate_pull_number, validate_repo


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


@pytest.mark.parametrize("bad_pull_number", [0, -1, -100, True, False])
def test_validate_pull_number_rejects_non_positive_pull_number(bad_pull_number):
    with pytest.raises(GitHubInvalidInputError, match="pull_number"):
        validate_pull_number(bad_pull_number)
