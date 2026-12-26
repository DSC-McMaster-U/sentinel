# CICD-003: Keep Untrusted PR Code Out of Privileged Workflows

## Why it matters

`pull_request_target` and `workflow_run` workflows can run with base-repository privileges, including secrets and a write-capable token. Checking out or executing untrusted pull-request code in that context can let an attacker steal credentials or modify the repository (the “pwn request” pattern).

Real-world example: in December 2024 attackers opened pull requests with crafted branch names that injected shell commands into a `pull_request_target` workflow in the `ultralytics/ultralytics` repository, running attacker-controlled code with base-repository privileges. This led to compromised PyPI releases (8.3.41 and 8.3.42) that shipped a cryptominer.

## Detection criteria

Deterministic risk signals in changed workflow YAML:

- Flag `pull_request_target` or `workflow_run` workflows that check out a PR head, fork ref, PR-controlled artifact, or other untrusted content.
- Raise severity when a subsequent step executes scripts/build/install commands from that content, or when secrets or write permissions are exposed to those steps.
- Treat `pull_request_target` alone as a review signal, not proof of vulnerability; labeling/commenting-only workflows can use it safely.
- Flag direct interpolation of attacker-controlled GitHub context values into `run:` scripts as a related injection signal, with context-specific evidence.

## Evidence

Cite separate lines for the privileged trigger, untrusted checkout/artifact use, and execution or secret/permission exposure. Explain which code is untrusted and how it reaches a privileged step.

## Severity guidance

- **Critical** when untrusted PR code executes in a privileged workflow with secrets or write-capable token access.
- **High** when untrusted code executes in a privileged workflow, even without an obvious secret reference.
- **Medium** for a privileged trigger plus checkout of PR content where execution cannot be established from the changed lines.
- No finding for a privileged trigger that only performs safe metadata operations without consuming untrusted code.

## Examples

- Safe: [read-only `pull_request` test workflow](../../evaluation/fixtures/safe/cicd-pinned-actions-read-only.json).
- Safe (close pair): [`pull_request_target` labeler that never checks out PR code](../../evaluation/fixtures/safe/cicd-pull-request-target-labeler.json).
- Unsafe: [PR head checkout and execution under `pull_request_target`](../../evaluation/fixtures/risky/cicd-pull-request-target-head-checkout.json).

## Deterministic versus agent-assisted

Trigger, checkout ref expressions, `run` commands, permissions, and explicit secret references can be parsed deterministically. Determining whether a custom action, artifact, cache, generated file, or called script contains attacker-controlled material can require data-flow analysis and agent-assisted review. Keep uncertain cases at a lower severity and request human review.

## Limitations and false positives

Static diff inspection may miss checkout behavior hidden in reusable workflows or custom actions, shell indirection, downloaded scripts, artifacts, and cache poisoning. `workflow_run` is not inherently unsafe. A workflow may need privileged metadata access; the security boundary is crossing untrusted data into privileged execution. Secret names and token permissions do not prove a value is reachable by a particular step.

## Implementation recommendations

Parse event triggers, checkout refs, commands, and per-job permissions; correlate steps within each job and report each evidence location. Treat expressions and YAML constructs conservatively. Recommend using `pull_request` for untrusted builds or splitting privileged metadata work from untrusted code execution.

## Implemented behavior and remaining limitations (#16)

The [shared input/status/identity policy](README.md#deterministic-cicd-implementation-16)
applies. Scalar, sequence and mapping triggers recognize `pull_request_target` and
`workflow_run`. A trigger alone produces no finding, preserving the metadata-only
labeler. The checker correlates visible steps within each job; trust is never
carried between jobs or diff hunks.

Supported untrusted checkout refs are exact `${{ ... }}` expressions using
`github.event.pull_request.head.sha`, `github.event.pull_request.head.ref`,
`github.head_ref` or `github.event.workflow_run.head_sha`. They must appear as the
`ref` of an `actions/checkout@...` step. A later checkout resets the active source.
Checkout alone is medium. Subsequent visible npm ci/install/test/run, yarn/pnpm
install/test/run/build,
Python script/pip/pytest, pip install, make, sh/bash script or `./script` commands
establish a supported execution signal at high severity; visible write permission
or secret/token exposure at that sink raises it to critical. Each finding cites
the event, checkout ref, execution and applicable exposure separately. One content
finding is emitted per job, preferring an execution chain with visible credentials,
then supported execution, otherwise the first untrusted checkout. All require human review.

Execution correlation is limited to the default checkout path and working
directory with default/bash/sh shells. Custom checkout paths, explicit working
directories, non-supported shells or visible `cd` commands retain a medium
checkout signal and return partial coverage. Conditional execution, shell control
flow, custom actions, checkout repository overrides, ref transformations, caches,
reusable-workflow internals and cross-job data flow are not resolved. A workflow_run
head SHA is a potential untrusted source; upstream provenance still requires review.
Artifact downloads under privileged triggers return partial coverage; an artifact
name does not prove PR ownership, and artifact execution findings are not implemented.

The related interpolation signal recognizes exact direct expressions in changed
`run` scalars for `github.head_ref`, `github.event.pull_request.{title,body,head.ref}`,
`github.event.issue.{title,body}` and `github.event.comment.body`. It reports once per
step, independently of checkout, at high severity or critical with a privileged
trigger and visible credentials/write permission. Evidence cites the run scalar's
start line (the block header for multiline scripts). It does not classify all
GitHub context as untrusted, interpret expression functions/bracket notation, or
prove exploitability for every shell. Passing values through `env` and quoting
them in the script does not trigger this direct-interpolation rule; later unsafe
evaluation of environment variables is outside its coverage.

- Risky: [direct title interpolation](../../evaluation/fixtures/risky/cicd-untrusted-title-in-script.json).
- Safe close pair: [title passed via env](../../evaluation/fixtures/safe/cicd-untrusted-title-via-env.json).

## References

- [GitHub: Securely using `pull_request_target`](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target)
- [GitHub: Secure use reference](https://docs.github.com/en/actions/reference/security/secure-use)
- [GitHub: Events that trigger workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)
