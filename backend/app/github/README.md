# backend/app/github/

GitHub integration: webhook payload parsing and signature verification, fetching
pull request metadata and diffs, and (later) posting approved reports back to pull
requests.


GitHub-specific normalization for Sentinel's shared models. The functions in
`normalization.py` transform parsed GitHub API responses without making network
requests.

## Normalization functions

- `normalize_repository(raw_repo)` returns a `Repository`.
- `normalize_files(raw_files)` returns a list of `ChangedFile` objects.
- `normalize_pull_request(raw_repo, raw_pull_request, raw_pr_files)` returns a
  validated `PullRequestInput` using the other two helpers.

Models are defined in [`../schemas/pull_request.py`](../schemas/pull_request.py).
For live retrieval, see the [intake service documentation](../services/README.md).

## Field mapping and validation

- Repository and PR URLs use `html_url` (the browser link), rather than `url`
  (the API endpoint).
- PR `body` maps to `description`; `user.login` maps to `author`.
- File `filename` maps to `path`; `previous_filename` maps to `previous_path`.
- Missing descriptions and patches are allowed. Renamed files require a previous
  path. All seven statuses in `FileChangeStatus` are supported.

Required missing keys raise `KeyError`; incorrect nested structures can raise
`TypeError`; invalid model values raise Pydantic `ValidationError`. The intake
service translates these normalization failures into `GitHubUpstreamError`.

## Tests

From `backend/`, with the backend dependencies installed:

```bash
python -m pytest tests/unit/test_normalization.py
```

## GitHub API references

- [Get a repository](https://docs.github.com/en/rest/repos/repos#get-a-repository)
- [Get a pull request](https://docs.github.com/en/rest/pulls/pulls#get-a-pull-request)
- [List pull request files](https://docs.github.com/en/rest/pulls/pulls#list-pull-requests-files)


> **TODO (Sprint 2, "Security Checks and GitHub Intake"):** live GitHub integration. Sprint 1 uses sample pull request data, so no live GitHub calls are needed yet.