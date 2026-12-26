# docs/security-checks/

One Markdown file per security check, named by ID (e.g. `DEP-001-install-scripts.md`, `CICD-001-unpinned-actions.md`).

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

## Release checks

The Release agent currently returns placeholder output. These specifications use Dockerfile changes already routed to it. They require read-only access to the patch and, when a hunk omits stage definitions or instruction boundaries, the Dockerfile text at the PR head. A diff line mapper and a Dockerfile instruction tokenizer should preserve physical line spans across continuations. REL-002 also needs shell tokenization for command and pipeline boundaries. No registry queries, builds or external downloads are needed.

Only report complete instructions touched by added lines. Skip deleted instructions and ambiguous or truncated input. The existing .dockerignore route carries no instructions for these rules. Extending coverage to Containerfile, Dockerfile variants or release workflows would require reviewing their routing and syntax first.

- [REL-001 · Mutable base image](REL-001-mutable-base-image.md)
- [REL-002 · Remote script piped to a shell](REL-002-remote-script-pipeline.md)
- [REL-003 · Remote artifact without a checksum](REL-003-remote-add-integrity.md)
