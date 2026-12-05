# docs/security-checks/

One Markdown file per security check, named by ID (e.g. `DEP-001-install-scripts.md`, `CICD-002-pin-actions-to-immutable-refs.md`).

Each check should document:

- **ID and title**
- **Why it matters**: the risk, with a real-world example if possible
- **Detection criteria**: exactly what the check looks for
- **Evidence**: what a finding must cite (file, line, package, version)
- **Severity guidance**
- **Safe and unsafe examples**, linked to `evaluation/fixtures/`
- **False-positive limitations**

## Initial dependency checks (#2)

- [DEP-001: npm unintended package installation (typosquatting)](DEP-001-npm-unintended-package-installation-package-typosquatting.md)
- [DEP-002: npm suspicious dependency installation scripts](DEP-002-npm-suspicious-dependency-installation-scripts.md)
- [DEP-003: npm vulnerable package version](DEP-003-npm-vulnerable-package-version.md)

## Initial CI/CD checks (#2)

- [CICD-001: Minimize `GITHUB_TOKEN` permissions](CICD-001-minimum-token-permissions.md)
- [CICD-002: Pin external actions to immutable refs](CICD-002-pin-actions-to-immutable-refs.md)
- [CICD-003: Keep untrusted PR code out of privileged workflows](CICD-003-untrusted-pr-code-in-privileged-workflows.md)

The representative safe and risky PR fixtures are linked from each check. These checks target changed GitHub Actions workflow YAML. They do not establish repository-wide effective permissions, action provenance, or complete data flow through custom actions and reusable workflows.

**Primary owners:** Jin + Behzad (#2)

## Deterministic CI/CD implementation (#16)

`backend/app/agents/cicd.run(AgentInput) -> AgentOutput` implements CICD-001/002/003
using the shared schemas. It inspects direct `.github/workflows/*.yml` and `*.yaml`
paths, skips removed workflows and uses a renamed file's current path. It makes
no network requests and never reads a workspace file as a substitute for PR head content.

### Diff and YAML coverage

Only a new file whose single hunk starts at head line 1, contains additions only,
and matches both hunk counts and the file's addition count is considered complete.
Modified, copied and renamed files are fragments even when they look complete;
their missing tail/context cannot be verified from this contract. Each hunk is
parsed separately, never concatenated across gaps. Removed lines do not advance
head coordinates. Evidence uses observed 1-based head lines, with `line_end: null`.

Permission and action-ref findings target added/modified declarations. Privileged
execution findings cover all supported risk visible within a parsed job in a
changed workflow, including unchanged context; injection findings target changed
run blocks. Removed-only risks and unchanged action references are not findings.
Fragments without a visible jobs map support local pinning checks on YAML step
sequences or a `steps:` map; other missing structure stays unknown. A fragment
cannot establish that the whole file is safe. Indented fragments do not establish
workflow-level permissions/events/jobs; a job name outside the hunk is not invented.

PyYAML's BaseLoader composes syntax nodes with source marks; it does not construct
Python objects or reinterpret `on` as a boolean. See the [parser documentation](https://pyyaml.org/wiki/PyYAMLDocumentation).
Comments, quotes, inline maps, block scripts and scalar/list/map events are supported.
Anchors, aliases, explicit tags, merge keys, duplicate mapping keys, duplicate step
IDs and unsupported checked field shapes are rejected. Dynamic permissions and
unsupported external `uses` expressions cannot be evaluated. This is a focused
checker, not a full GitHub Actions schema validator or expression interpreter.

### Status and identity

- `success`: supported complete workflows processed, or no relevant active workflow;
  findings may be empty. Success does not promise coverage of every security pattern.
- `partial`: at least one source was checked, but a fragment, rejected file or
  unresolved artifact/path/shell case limits coverage. Useful findings are retained.
- `failure`: relevant inputs exist but none could be checked, including missing or
  truncated patches, all malformed YAML, or deletion-only hunks without surviving text.

Partial/failure always includes an error message; success has none. Findings from
other valid files survive a malformed file. Rejected sources are not scanned by
regex fallback. Unexpected programming exceptions propagate instead of becoming success.

Finding IDs come from the shared schema, with production check IDs and subject keys:
workflow `permissions`; job `jobs/<job_id>/permissions`; reusable workflow
`jobs/<job_id>/uses`; privileged content `jobs/<job_id>`; action or injection step
`jobs/<job_id>/steps/id/<step_id>/{uses|run}`, falling back to
`jobs/<job_id>/steps/index/<zero_based_index>/{uses|run}`. Index identities change
when steps are reordered. In incomplete step fragments the pinning key is
`fragment/uses/<action_without_ref>/<zero_based_occurrence>` across all visible
hunks; changing visible context may change this fallback identity. Distinct
occurrences remain distinct, with no line numbers, refs or commit SHAs in keys.

Confidence values are deterministic evidence-strength labels, not calibrated
probabilities: 0.95 for explicit declarations/references, 0.9 for correlated
execution or interpolation, 0.75 for checkout without proven execution and 0.7
for narrow-write necessity heuristics. Human review is independent: requested for
narrow-write judgments, elevated/incomplete pinning findings and all CICD-003 findings.
