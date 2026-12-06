# Shared Contracts (#7)

The schemas behind `backend/app/schemas/`. Every example below was generated
directly from the Pydantic models and validated against them, so these
payloads are guaranteed to pass validation as written.

**Owners:** Ronn + Neel. Tag both on any PR that changes a schema here.

## Flow

```
PullRequestInput --> (per agent) AgentInput --> AgentOutput --> combine_findings() --> ReviewReport
```

A `PullRequestInput` is the whole normalized PR. The workflow slices it into
a smaller `AgentInput` per agent (only the files that agent cares about).
Each agent returns an `AgentOutput` containing zero or more `SecurityFinding`
objects. `combine_findings()` merges every agent's output into one
deduplicated `ReviewReport`.

## `PullRequestInput`

Defined in `backend/app/schemas/pull_request.py`. The normalized pull
request the review workflow operates on.

```json
{
  "repository": {
    "owner": "DSC-McMaster-U",
    "name": "sentinel",
    "full_name": "DSC-McMaster-U/sentinel",
    "url": "https://github.com/DSC-McMaster-U/sentinel",
    "default_branch": "main"
  },
  "pr_number": 42,
  "title": "Bump lodash to 4.17.21",
  "description": "Routine dependency bump",
  "author": "ronnphil",
  "base_branch": "main",
  "head_branch": "deps/bump-lodash",
  "base_sha": "abc123",
  "head_sha": "def456",
  "url": "https://github.com/DSC-McMaster-U/sentinel/pull/42",
  "created_at": "2026-11-10T12:00:00Z",
  "updated_at": "2026-11-10T12:05:00Z",
  "files_changed": [
    {
      "path": "package.json",
      "status": "modified",
      "additions": 1,
      "deletions": 1,
      "patch": "-  \"lodash\": \"4.17.20\"\n+  \"lodash\": \"4.17.21\"",
      "previous_path": null
    }
  ]
}
```

## `ChangedFile`

Defined in `backend/app/schemas/pull_request.py` and shared by
`PullRequestInput.files_changed` and `AgentInput.changed_files`.

`status` accepts these exact lowercase values: `added`, `modified`,
`removed`, `renamed`, `copied`, `changed`, and `unchanged`. Unknown values
are rejected. A single file list can contain different statuses, and each
status is preserved when serialized to JSON.

`path` must be nonempty. `additions` and `deletions` must be nonnegative;
zero is valid, including for a file with `status: "changed"` and no text
diff. `patch` may be omitted or explicitly `null`. A `renamed` file
requires a nonempty `previous_path`; the other statuses do not require it.

For example, this file entry is valid:

```json
{
  "path": "scripts/build.sh",
  "status": "changed",
  "additions": 0,
  "deletions": 0,
  "patch": null,
  "previous_path": null
}
```

## `AgentInput`

Defined in `backend/app/schemas/agent.py`. The slice of a PR that one agent
sees: just the files relevant to that agent's check.

> Note: `AgentInput.changed_files` reuses the same `ChangedFile` as
> `PullRequestInput.files_changed` (`path`, `status`, `additions`,
> `deletions`, `patch`, `previous_path`), so there is one shared shape. The
> workflow only narrows the list down to the files each agent cares about.
> `AgentInput.commit_sha` is the single commit under review, which is the
> PR's `head_sha`.

```json
{
  "pr_number": 42,
  "commit_sha": "def456",
  "repo_url": "https://github.com/DSC-McMaster-U/sentinel",
  "changed_files": [
    {
      "path": "package.json",
      "status": "modified",
      "additions": 1,
      "deletions": 1,
      "patch": "-  \"lodash\": \"4.17.20\"\n+  \"lodash\": \"4.17.21\"",
      "previous_path": null
    }
  ]
}
```

## `AgentOutput` (containing a `SecurityFinding`)

Defined in `backend/app/schemas/agent.py` and `finding.py`. `severity` is
one of `critical`, `high`, `medium`, `low` (case-insensitive on input,
normalized to lowercase). `status` is one of `success`, `failure`,
`partial`; `error_message` must be set whenever `status` isn't `success`,
and every finding's `agent` must match `agent_name`.

Every finding requires a fixed `check_id` and a `subject` with a repository-relative
`file_path` and a check-specific `key`. Examples of keys are
`dependencies/lodash`, `scripts/postinstall`, `jobs/build/steps/checkout`, and
`stage/build/base-image`. Checks must provide consistent keys from the objects
they inspect, not generated descriptions or line numbers. Separate occurrences
need distinct subject keys; one check on one subject represents one finding.

`id` is computed by the backend and included in serialized findings. Agents do
not assign it; any supplied `id` is ignored and recomputed. The format is
`fnd_v1_` plus the SHA-256 hex digest of the UTF-8 JSON array
`[agent, check_id, subject.file_path, subject.key]`, serialized with Python's
default ASCII escaping and compact separators. Wording, evidence, severity and
commit changes do not affect the ID. Renaming the subject or its file creates a
new identity; rename reconciliation is not implemented.

IDs are scoped to a repository and PR. Future storage must use
`(repository, pr_number, finding.id)` for history and retain the commit on each
decision. An ID persists after resolution; it does not encode review status.
This contract adds no persistence or automatic closure. `example.*`, `mock.*`
and `fixture.*` check IDs in this repo are illustrative, not approved #2 rules.

```json
{
  "agent_name": "dependency",
  "findings": [
    {
      "agent": "dependency",
      "check_id": "example.dependency.changelog-review",
      "subject": {
        "file_path": "package.json",
        "key": "dependencies/lodash"
      },
      "title": "Dependency version bump has no changelog review",
      "description": "package.json bumps lodash from 4.17.20 to 4.17.21 with no changelog or release notes link in the PR.",
      "severity": "low",
      "recommendation": "Link the upstream release notes in the PR description before merging.",
      "evidence": [
        {
          "file_path": "package.json",
          "line_start": 12,
          "line_end": 12,
          "observation": "lodash version changed with no accompanying justification."
        }
      ],
      "confidence": 0.6,
      "uncertainty": [
        "Did not check whether CI already pins a lockfile hash for this package."
      ],
      "requires_human_review": false,
      "id": "fnd_v1_97519b8d85c01e6d470060e411c9aa3a333e1bd933ecc63a0f345742d4fe69ba"
    }
  ],
  "status": "success",
  "error_message": null
}
```

### Subject-key conventions (#36)

A finding's identity is `[agent, check_id, subject.file_path, subject.key]`, so each
check must build `subject` the same way on every scan. The key names the flagged
object, never the wording, location or severity of the finding.

**Rules for every check**

- `file_path` is repository-relative with `/` separators, no leading `./` or `/`, and
  the case Git reports. The same manifest in two directories (e.g. `package.json`
  and `web/package.json`) is two subjects.
- `key` is `/`-separated, from the broadest object to the narrowest, with no leading
  or trailing `/` and no empty segments. Fixed segments (`dependencies`, `jobs`,
  `steps`, `advisories`, ...) are written exactly as in the tables below. Values
  taken from the inspected file (package names, job IDs, step IDs, advisory IDs) are
  copied verbatim; their case is significant.
- A key never contains line numbers, versions, severity, descriptions or commit SHAs.
  Moving a line, rewording a finding, changing its severity or bumping a version
  therefore keeps the ID.
- One check on one subject is one finding. If a check can report several
  occurrences in the same file, extend the key down to the narrowest object so each
  gets its own ID.
- Renaming a package, job, step ID or file produces a new ID (no rename
  reconciliation, as above). A step without an `id` is keyed by its zero-based
  position in `steps`, so inserting a step before it changes its ID; give steps an
  `id` to keep identities stable.
- Different checks never collide even on the same subject, because `check_id` is
  part of the ID.

**Dependency keys** (check IDs from `docs/security-checks/`; matches the #15
implementation in `backend/app/agents/dependency/checks.py`)

| Check | `file_path` | `key` | Example |
| --- | --- | --- | --- |
| DEP-001 typosquatting | manifest | `<section>/<package>` | `package.json`, `dependencies/lodash` |
| DEP-002 install script in a dependency | manifest, or lockfile for a resolved package | `<section>/<package>` or `packages/<lockfile entry>` | `package-lock.json`, `packages/node_modules/@scope/pkg` |
| DEP-003 vulnerable version | the file holding the resolved version (lockfile if changed, else manifest) | `<package key>/advisories/<GHSA id>` | `package-lock.json`, `packages/node_modules/fast-xml-parser/advisories/GHSA-6w63-h3fj-q4vw` |

- `<section>` is the manifest field: `dependencies`, `devDependencies`,
  `optionalDependencies`, `peerDependencies` or `overrides`. The same package in two
  sections is two subjects. A scoped name (`@scope/name`) is used as written. When a
  diff does not show which section a line belongs to, the section defaults to
  `dependencies`.
- The project's own lifecycle scripts (`scripts/<hook>`) are not flagged by the
  initial checks, so they have no key yet. A later check that flags them should
  use `scripts/<hook>` and add it here.
- An aliased dependency is keyed by the name declared in the manifest, not the
  package it resolves to.
- `<lockfile entry>` is the lockfile's own entry path. The initial checks key
  top-level `package-lock.json` entries as `node_modules/<package>` under
  `packages`. A nested entry (`node_modules/foo/node_modules/bar`) would use its full
  path. For `yarn.lock` and `pnpm-lock.yaml` use the package name, and append
  `@<resolved version>` only when the same name resolves to several versions in that
  file, so entries stay distinct.
- DEP-003 adds the advisory ID because two advisories on one package are two
  findings. A new advisory on the same package is a new ID; a version bump that stays
  affected by the same advisory keeps its ID.

**CI/CD keys** (implemented in #16)

| Check | `file_path` | `key` |
| --- | --- | --- |
| CICD-001 workflow-level permissions | `.github/workflows/<file>` | `permissions` |
| CICD-001 job-level permissions | `.github/workflows/<file>` | `jobs/<job id>/permissions` |
| CICD-002 action used by a step | `.github/workflows/<file>` | `jobs/<job id>/steps/id/<step id>/uses` or `jobs/<job id>/steps/index/<n>/uses` |
| CICD-002 reusable workflow used by a job | `.github/workflows/<file>` | `jobs/<job id>/uses` |
| CICD-003 privileged job consuming untrusted head code | `.github/workflows/<file>` | `jobs/<job id>` |
| CICD-003 untrusted context in a script | `.github/workflows/<file>` | `jobs/<job id>/steps/id/<step id>/run` or `jobs/<job id>/steps/index/<n>/run` |

When a diff shows only a steps fragment instead of a whole workflow, CICD-002 keys
each action as `fragment/uses/<action>/<n>`, where `<action>` is the `uses` value
without its `@ref` and `<n>` counts earlier occurrences of the same action (zero-based).

Job IDs and step IDs are GitHub's own identifiers, so they cannot contain `/` and
the segments stay unambiguous. Workflow-level and job-level keys differ, so the same
scope declared at both levels stays two findings.

`example.*`, `mock.*` and `fixture.*` check IDs predate these conventions;
the representative keys are checked in `backend/tests/unit/test_subject_keys.py`.

## `ReviewReport` (combined findings)

Defined in `backend/app/schemas/review_report.py`. Built by
`combine_findings(outputs, pr_number=..., repo_url=..., commit_sha=...)`,
which takes the `AgentOutput` from every agent that ran, merges their
findings, keeps the first occurrence of each finding ID, sorts by severity,
and flags `requires_human_review` whenever
any individual finding needs it, or any agent failed or only partially
completed.

```json
{
  "pr_number": 42,
  "repo_url": "https://github.com/DSC-McMaster-U/sentinel",
  "commit_sha": "def456",
  "generated_at": "2026-11-11T09:00:00Z",
  "findings": [
    {
      "agent": "dependency",
      "check_id": "example.dependency.changelog-review",
      "subject": {
        "file_path": "package.json",
        "key": "dependencies/lodash"
      },
      "title": "Dependency version bump has no changelog review",
      "description": "package.json bumps lodash from 4.17.20 to 4.17.21 with no changelog or release notes link in the PR.",
      "severity": "low",
      "recommendation": "Link the upstream release notes in the PR description before merging.",
      "evidence": [
        {
          "file_path": "package.json",
          "line_start": 12,
          "line_end": 12,
          "observation": "lodash version changed with no accompanying justification."
        }
      ],
      "confidence": 0.6,
      "uncertainty": [
        "Did not check whether CI already pins a lockfile hash for this package."
      ],
      "requires_human_review": false,
      "id": "fnd_v1_97519b8d85c01e6d470060e411c9aa3a333e1bd933ecc63a0f345742d4fe69ba"
    }
  ],
  "agents_run": ["dependency"],
  "agents_failed": [],
  "agents_partial": [],
  "requires_human_review": false
}
```

## Dependency note

`review_report.py` imports `SecurityFinding` from `finding.py` and
`AgentOutput` from `agent.py`, so a change to either schema can affect
`combine_findings()` and the `ReviewReport` example above.
