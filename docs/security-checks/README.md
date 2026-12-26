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

`backend/app/agents/cicd.run(AgentInput) -> AgentOutput` runs CICD-001/002/003 on
`.github/workflows/*.yml` and `*.yaml`. Removed workflows are skipped; renamed
files use their current path. The checker uses the submitted patch, without
fetching files or executing workflow code.

### Input and coverage

Only an added file with one complete hunk starting at line 1 and matching line
counts is treated as a complete workflow. Modified, copied and renamed files are
fragments. Hunks are parsed separately, and evidence keeps 1-based head-file line
numbers with `line_end: null`. Indented fragments cannot establish workflow scope
or a job name outside the hunk; visible step sequences still support pinning checks.

Permission and pinning checks report changed declarations. Privileged execution
checks use supported risk visible within a job; interpolation checks use changed
run blocks. Removed lines and unchanged action references are not reported.

PyYAML composes syntax nodes without constructing objects and preserves `on` as a
string. Anchors, aliases, explicit tags, merge keys, duplicate keys/step IDs,
dynamic permissions and unsupported checked field shapes are rejected.

- `success`: supported complete input processed, or no active workflows to check.
- `partial`: some input checked, but fragments or unsupported cases limit coverage.
- `failure`: no relevant input could be checked, including missing/truncated patches,
  malformed YAML or deletion-only hunks without surviving text.

Partial/failure includes an error message. Findings from valid files are retained.
Rule-specific patterns, severity and limitations are listed in each check document.

### Finding conventions

The shared schema computes IDs from the agent, check ID and subject. Subject keys are:

| Target | Key |
| --- | --- |
| Workflow permissions | `permissions` |
| Job permissions | `jobs/<job_id>/permissions` |
| Reusable workflow | `jobs/<job_id>/uses` |
| Privileged content | `jobs/<job_id>` |
| Action or interpolation step | `jobs/<job_id>/steps/id/<step_id>/{uses\|run}` |
| Step without an ID | `jobs/<job_id>/steps/index/<zero_based_index>/{uses\|run}` |
| Incomplete step fragment | `fragment/uses/<action_without_ref>/<zero_based_occurrence>` |

Index/occurrence keys can change when steps or visible context change. Line numbers,
refs and commit SHAs are excluded. Confidence is a fixed evidence-strength value:
0.95 for declarations/refs, 0.9 for execution/interpolation, 0.75 for checkout alone
and 0.7 for narrow-write heuristics. It is not a calibrated probability; human-review
rules are documented per check.

## Release checks

The Release agent currently returns placeholder output. These specifications use Dockerfile changes already routed to it. They require read-only access to the patch and, when a hunk omits stage definitions or instruction boundaries, the Dockerfile text at the PR head. A diff line mapper and a Dockerfile instruction tokenizer should preserve physical line spans across continuations. REL-002 also needs shell tokenization for command and pipeline boundaries. No registry queries, builds or external downloads are needed.

Only report complete instructions touched by added lines. Skip deleted instructions and ambiguous or truncated input. The existing .dockerignore route carries no instructions for these rules. Extending coverage to Containerfile, Dockerfile variants or release workflows would require reviewing their routing and syntax first.

- [REL-001 · Mutable base image](REL-001-mutable-base-image.md)
- [REL-002 · Remote script piped to a shell](REL-002-remote-script-pipeline.md)
- [REL-003 · Remote artifact without a checksum](REL-003-remote-add-integrity.md)
