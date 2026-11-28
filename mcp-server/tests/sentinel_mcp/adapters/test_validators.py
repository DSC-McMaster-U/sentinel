import pytest
from sentinel_mcp.adapters import GitHubInvalidInputError
from sentinel_mcp.adapters.validators import validate_get_pr_files_inputs


def test_validate_inputs_rejects_improper_inputs():
    try:
        with pytest.raises(GitHubInvalidInputError, match="owner/repo"):
            validate_get_pr_files_inputs("abc", 2)
        with pytest.raises(GitHubInvalidInputError, match="pull_number"):
            validate_get_pr_files_inputs("owner/repo", -1)
    finally:
        pass
