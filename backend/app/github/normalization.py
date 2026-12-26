from typing import Any

from app.schemas.pull_request import ChangedFile, PullRequestInput, Repository


def normalize_repository(
    raw_repo: dict[str, Any]) -> Repository:
    '''Normalizes raw_repo information into agreeded upon Pydantic Model Repository()'''
    
    normalized_repo = Repository(
        owner = raw_repo["owner"]["login"], 
        name = raw_repo["name"],
        full_name=raw_repo["full_name"],
        url=raw_repo["html_url"],
        default_branch=raw_repo["default_branch"]
    )

    return normalized_repo

def normalize_files(raw_files: list[dict[str, Any]])-> list[ChangedFile]:
    '''Normalizes information about files in PR into agreeded upon Pydantic Model ChangedFile'''
    normalized_files = [
            ChangedFile(
                path=file["filename"],
                status=file["status"],
                additions=file["additions"],
                deletions=file["deletions"],
                patch=file.get("patch"),
                previous_path=file.get("previous_filename"),
            )
            for file in raw_files
        ]
    return normalized_files

def normalize_pull_request(
        raw_repo: dict[str, Any], 
        raw_pull_request: dict[str, Any], 
        raw_pr_files: list[dict[str, Any]]) -> PullRequestInput:
    
    """Convert raw GitHub repository, PR and file responses into shared models. """

    return PullRequestInput(
        repository=normalize_repository(raw_repo),
        pr_number=raw_pull_request["number"],
        title=raw_pull_request["title"],
        description=raw_pull_request.get("body"),
        author=raw_pull_request["user"]["login"],
        base_branch=raw_pull_request["base"]["ref"],
        head_branch=raw_pull_request["head"]["ref"],
        base_sha=raw_pull_request["base"]["sha"],
        head_sha=raw_pull_request["head"]["sha"],
        url=raw_pull_request["html_url"],
        created_at=raw_pull_request["created_at"],
        updated_at=raw_pull_request["updated_at"],
        files_changed=normalize_files(raw_pr_files)
    )

    
