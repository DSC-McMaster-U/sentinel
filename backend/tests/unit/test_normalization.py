from app.github.normalization import normalize_repository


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