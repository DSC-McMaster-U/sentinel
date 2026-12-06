# evaluation/

Fixtures and scripts for checking Sentinel findings against labelled pull requests.
Existing evaluation owners: Sarthak + Rohit (#6). Expanded coverage is tracked in #34.

## Run locally

Use the backend environment from [onboarding](../docs/onboarding/GETTING_STARTED.md).
CI targets Python 3.12. From the repository root:

```bash
python -m pip install -r backend/requirements.txt
python evaluation/scripts/run_evaluation.py --check-fixtures
python evaluation/scripts/reproduce.py
```

`reproduce.py` runs each mode twice, compares complete per-case results and saved
reports, and checks replay against the real CI/CD run. Reports go to
[results/](results/); [reproducibility.json](results/reproducibility.json) records the
comparison and report hashes (with LF newlines). Use `--output-dir` to write a separate run.

To run or replay a specific scope:

```bash
python evaluation/scripts/run_evaluation.py --runner runners:mock_review --case-pattern 'cicd-*'
python evaluation/scripts/run_evaluation.py --runner runners:cicd_review --case-pattern 'cicd-*' --save-actual-dir evaluation/results/actual
python evaluation/scripts/run_evaluation.py --actual-dir evaluation/results/actual --case-pattern 'cicd-*'
```

`--case-pattern` matches fixture basenames; repeated patterns select their union.
The default is all cases. The full dataset is validated before filtering, and an
empty selection is an error. JSON reports list both selected and excluded cases.

Exit codes: `0` means every selected case ran, even if scores are poor; `1` means
at least one case failed or had incomplete coverage; `2` means a dataset or runner
configuration error. The real CI/CD commands currently return `1` because the
SHA-bump fragment is partial. `reproduce.py` succeeds when repeated runs and replay
agree, including their errors; it is not a security quality gate.

## Dataset

There are 34 PR fixtures: 16 safe, 18 risky, with 24 expected findings.

| Scope | Safe | Risky | Purpose |
| --- | --- | --- | --- |
| Dependency only | 6 | 7 | Existing examples plus a manifest-range/lockfile boundary pair |
| CI/CD only | 7 | 7 | Permissions, pinning, privileged execution and interpolation |
| Mixed dependency + workflow + docs | 1 | 3 | All four safe/risky dependency/workflow combinations |
| Docs only | 1 | 0 | No security agent should run |
| Release only | 1 | 1 | Retained legacy examples; release implementation is unavailable |

New cases added for #34:

- `dep-lockfile-range-{safe,risky}`: the same `^4.1.3` declaration resolves to
  fast-xml-parser 4.2.4 or 4.2.3. Labels cover GHSA-6w63-h3fj-q4vw only.
- `mixed-safe`, `mixed-dependency-risk`, `mixed-cicd-risk`, `mixed-both-risk`:
  manifest, lockfile, workflow and docs in every PR. Workflow risk changes direct
  PR-title interpolation to quoted environment-variable transport.
- `cicd-multifile-{pinned-safe,mutable-risky}`: repeated actions across two workflows,
  jobs and steps must keep separate subjects and findings.
- `cicd-reusable-{pinned-safe,mutable-risky}`: SHA versus branch refs with inherited secrets.
- `cicd-job-permissions-{read-safe,write-risky}`: a job overrides workflow permissions.

Expectations come from the [check specifications](../docs/security-checks/README.md)
and visible scenario evidence, not copied checker output. The dependency boundary
uses a [frozen research excerpt](providers/npm-advisories.json). It is input context
for future #15 integration, not an advisory service or a dependency detector. Its
source is the existing DEP-003 document; a full advisory response/provider contract
is still missing. No fixture package or workflow command is executed.

Existing dependency annotations retain their provisional `fixture.*` IDs and
historical severity/review labels. The new advisory cases use `DEP-003` and the
existing package/advisory subject convention. Other legacy cases, such as HTTP
tarballs and hook-only findings, still need reconciliation with #15's actual scope.
CI/CD annotations use the existing production CICD-001/002/003 IDs and subjects.

### Adding fixtures

1. Add a `PullRequestInput` JSON file under `fixtures/safe/` or `fixtures/risky/`.
   Use a unique basename, synthetic repository data and fake credentials.
2. Add `expected-findings/<same-name>.json` with `fixture`, `label`, `summary` and
   `findings`. Safe cases require `[]`; risky cases require at least one finding.
3. Findings use the shared `SecurityFinding` schema, including `check_id`, `subject`,
   severity, evidence, confidence, uncertainty and `requires_human_review`.
4. Evidence must reference a changed file and its entire head-line span must be
   visible in the patch, including across multiple hunks. Missing patches cannot
   validate annotated evidence. Run `--check-fixtures` before measuring results.

Malformed dataset JSON belongs in temporary test data. Valid PRs containing broken
workflow/manifest content are exercised in reliability tests, not labelled clean.
The dependency [example criteria](fixtures/dependency-examples.md) remain available.

## Results

Measured locally with Python 3.14; exact mode, minimum severity `low`, tolerance 2.
The report provenance includes package versions, source revision/hash, dataset hash,
runner, supported agents/check IDs, and all selected/excluded case names. Report
time is fixed to each fixture's `updated_at`; findings and coverage are preserved.

The #34 branch reuses the completed #16 implementation at `1394927`. PR #52 remains
unmerged, so this is a local prerequisite branch. These measurements use the local
#34 working tree, identified by `source_sha256`; `source_revision` identifies its
base commit. Results from a later commit/environment will record that revision and
environment instead. Repeating the same checkout must reproduce cases and metrics.

| Mode | Selected / evaluated | Errors | TP / FP / FN | Precision / recall / F1 | PR FPR | PR miss rate |
| --- | --- | --- | --- | --- | --- | --- |
| Mock, full dataset | 34 / 34 | 0 | 0 / 17 / 24 | 0 / 0 / 0 | 7/16 | 18/18 |
| Mock, CI/CD subset | 14 / 14 | 0 | 0 / 0 / 11 | n/a / 0 / 0 | 0/7 | 7/7 |
| Real CI/CD, same subset | 14 / 13 | 1 | 11 / 0 / 0 | 1 / 1 / 1 | 0/6 | 0/7 |
| Real CI/CD, full coverage audit | 34 / 14 | 20 | 11 / 0 / 0 | 1 / 1 / 1 | 0/7 | 0/7 |

The first two modes call `runners:mock_review`, which delegates to the existing
content-blind mock service. Real modes call `runners:cicd_review`, using actual
intake, #16 checks and synthesis. They never substitute dependency/release mock
findings. On the completed CI/CD cases, check ID, subject, severity and human-review
agreement are all 1.0, with no semantic mismatches.

Both CI/CD modes select the same 14 inputs and labels. The real runner returns
partial for the existing safe SHA-bump diff, so it has one fewer successful safe
case. It is not counted as a clean scan. The full coverage audit has 17 unavailable
dependency cases, two unavailable release cases and this one partial CI/CD case.
Its rates describe completed cases only, not all 34 PRs or combined-check accuracy.

### Remaining integration gaps

As checked on December 5, 2026, #15 and #33 are open with no available implementation
PR/branch in this repository. The dependency agent is still a placeholder on main.
The evaluation adapter explicitly reports failure when dependency or release is
routed, while keeping useful real CI/CD findings in the report.

Combined dependency + CI/CD performance remains pending #15's real checks and
frozen-input provider interface, plus #33's adapters/failure isolation. Controlled
dependency nodes in integration tests are labelled test doubles and are not used
for performance measurement. Graph node exceptions currently propagate; tests
verify that boundary and the evaluator's per-case error handling separately.
The open #9 graph-service PR does not provide those missing real dependency checks.

## Matching and metrics

`exact` matching retains the existing agent + exact title + set of evidence
(file, start, end) rule. A null end differs from an explicit equal end. Duplicate
actual findings count as extra false positives. The exploratory `location` mode
matches nearby evidence, prefers equal severity and ignores title; do not compare
scores between modes. Stable backend IDs are separate from detection matching.

Matched findings also receive diagnostics for check ID, subject, severity, evidence
and eligible review flags. Legacy `passed` still means detection matched;
`semantic_passed` additionally requires no diagnostic mismatches. Console output
shows `MISMATCH` rather than hiding a wrong field behind PASS. Fixtures with
`score_human_review: false` keep their review-agreement exclusion.

| Metric | Definition |
| --- | --- |
| Precision | TP / (TP + FP) |
| Recall | TP / (TP + FN) |
| F1 | 2TP / (2TP + FP + FN) |
| PR false-positive rate | Successfully evaluated safe PRs with findings / successfully evaluated safe PRs |
| PR miss rate | Successfully evaluated risky PRs with zero matches / risky PRs with expected findings above threshold |
| Field agreement | Matched pairs with equal field values / matched pairs eligible for that field |

`pr_miss_rate` is an additive alias for the existing `false_negative_rate`; it is
not `1 - recall`. Threshold filtering applies to both expected and actual findings.
Zero denominators are `null` in JSON and `n/a` in text. Partial/failure reports and
crashes count as errors, retain available coverage/findings, and are excluded from
detection denominators. This is a small synthetic regression set, not an estimate
of security accuracy or calibrated confidence.

## Tests

From `backend/`, run `python -m ruff check .` and `python -m pytest`.
From the root, run `python -m ruff check evaluation/scripts`, fixture validation,
and `git diff --check`. Existing harness tests remain in `backend/tests/unit/`;
new integration tests are in `backend/tests/integration/` and cover multi-file
routing, real CI/CD findings, deduplication, partial/failure results and crashes.
CI targets Python 3.12; the recorded local runs use Python 3.14.
