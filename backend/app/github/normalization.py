from app.schemas.pull_request import PullRequestInput, Repository
from typing import Any 


def normalize_repository(raw_repo: dict[str, Any]) -> Repository:
    '''Normalizes raw_repo information into agreeded upon Pydantic Model Repository()'''
    
    normalized_repo = Repository(
        owner = raw_repo["owner"]["login"], 
        name = raw_repo["name"],
        full_name=raw_repo["full_name"],
        url=raw_repo["html_url"],
        default_branch=raw_repo["default_branch"]
    )

    return normalized_repo

def normalize_pull_request() -> PullRequestInput:
    '''Normalizes data to the agreeded upon pydantic model PullRequestInput()'''
    return PullRequestInput(None)

    
