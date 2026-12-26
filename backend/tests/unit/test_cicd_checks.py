"""Security behavior, source evidence and contract regressions for issue #16."""

import json
from pathlib import Path

import pytest

from app.agents.cicd import run
from app.schemas import AgentInput, AgentOutput, ChangedFile

SHA = "a" * 40
PATH = ".github/workflows/test.yml"


def added(text, **kwargs):
    lines = text.strip("\n").splitlines()
    return ChangedFile(
        path=kwargs.pop("path", PATH), status="added", additions=len(lines), deletions=0,
        patch=f"@@ -0,0 +1,{len(lines)} @@\n" + "\n".join("+" + s for s in lines),
        **kwargs,
    )


def analyze(*files):
    return run(AgentInput(pr_number=16, commit_sha="head", repo_url="https://example.invalid/repo",
                          changed_files=list(files)))


def workflow(steps, *, event="pull_request", permissions="contents: read", job_extra=""):
    return (f"on: {event}\npermissions: {{{permissions}}}\njobs:\n  test:\n"
            f"    runs-on: ubuntu-latest\n{job_extra}    steps:\n" + steps)


def findings(output, rule):
    return [f for f in output.findings if f.check_id == rule]


@pytest.mark.parametrize("permission", ["read-all", "{}", "{contents: read}"])
def test_read_permissions(permission):
    output = analyze(added(f"on: push\npermissions: {permission}\njobs: {{}}"))
    assert output.status == "success"
    assert output.findings == []


def test_missing_permissions_are_unknown():
    assert analyze(added("on: push\njobs: {}" )).findings == []


@pytest.mark.parametrize("job_level", [False, True])
def test_write_all(job_level):
    text = workflow("      - run: npm test")
    if job_level:
        text = text.replace("    runs-on:", "    permissions: write-all\n    runs-on:")
    else:
        text = text.replace("{contents: read}", "write-all")
    output = analyze(added(text))
    finding, = findings(output, "CICD-001")
    assert finding.severity == "medium"
    assert finding.subject.key == ("jobs/test/permissions" if job_level else "permissions")
    assert finding.evidence[0].line_start == (5 if job_level else 2)
    assert not finding.requires_human_review
    assert "Fork" in " ".join(finding.uncertainty)


@pytest.mark.parametrize("permission,severity", [
    ("contents: write", "low"), ("contents: write, actions: write", "medium"),
])
def test_explicit_writes_are_reviewable(permission, severity):
    finding, = analyze(added(workflow("      - run: npm test", permissions=permission))).findings
    assert finding.severity == severity
    assert finding.requires_human_review == (severity == "low")


def test_publishing_write_not_assumed_unnecessary():
    assert analyze(added(workflow("      - run: gh release create v1", permissions="contents: write"))).findings == []


@pytest.mark.parametrize("ref", ["v4", "main", "abc123", "a" * 39, "g" * 40])
def test_mutable_action_refs(ref):
    finding, = analyze(added(workflow(f"      - uses: 'owner/repo/subpath@{ref}' # comment"))).findings
    assert finding.check_id == "CICD-002"
    assert finding.severity == "medium"
    assert finding.evidence[0].line_start == 7


@pytest.mark.parametrize("reference", [f"owner/repo@{SHA.upper()}", "./action", "docker://image:latest"])
def test_excluded_or_pinned_action_refs(reference):
    assert analyze(added(workflow(f"      - uses: {reference}"))).findings == []


@pytest.mark.parametrize("extra", ["secrets: inherit", "secrets: {key: '${{ secrets.KEY }}'}"])
def test_reusable_workflow(extra):
    text = ("on: push\njobs:\n  reusable:\n    uses: owner/repo/.github/workflows/test.yml@main\n"
            f"    {extra}")
    finding, = analyze(added(text)).findings
    assert finding.subject.key == "jobs/reusable/uses"
    assert finding.severity == "high"
    assert len(finding.evidence) == 2


@pytest.mark.parametrize("extra", [
    "        env: {KEY: '${{ secrets.KEY }}'}\n",
    "        with: {token: '${{ github.token }}'}\n",
])
def test_unpinned_action_receiving_credentials(extra):
    finding, = analyze(added(workflow("      - uses: owner/repo@v1\n" + extra))).findings
    assert finding.severity == "high"
    assert len(finding.evidence) == 2


def checkout(ref="github.event.pull_request.head.sha", path=None):
    return (f"      - uses: actions/checkout@{SHA}\n"
            f"        with:\n          ref: ${{{{ {ref} }}}}\n"
            + (f"          path: {path}\n" if path else ""))


@pytest.mark.parametrize("event", ["pull_request_target", "[push, pull_request_target]", "{pull_request_target: {types: [opened]}}"])
def test_privileged_execution(event):
    text = workflow(checkout() + "      - run: npm ci\n        env: {KEY: '${{ secrets.KEY }}'}",
                    event=event)
    finding, = findings(analyze(added(text)), "CICD-003")
    assert finding.severity == "critical"
    assert [e.line_start for e in finding.evidence] == [1, 9, 10, 11]
    assert finding.requires_human_review


@pytest.mark.parametrize("sink,severity", [
    ("", "medium"), ("      - run: echo done", "medium"),
    ("      - run: npm test", "high"),
    ("      - run: yarn --version", "medium"),
    ("      - run: pnpm --version", "medium"),
    ("      - run: make --version", "medium"),
    ("      - run: bash -c 'echo safe'", "medium"),
])
def test_checkout_severity(sink, severity):
    output = analyze(added(workflow(checkout() + sink, event="pull_request_target")))
    finding, = findings(output, "CICD-003")
    assert finding.severity == severity


def test_ordinary_pr_does_not_establish_privileged_execution():
    assert findings(analyze(added(workflow(checkout() + "      - run: npm test"))), "CICD-003") == []


def test_read_only_job_override_prevents_critical():
    text = workflow(checkout() + "      - run: npm test", event="pull_request_target",
                    job_extra="    permissions: {contents: read}\n")
    text = text.replace("permissions: {contents: read}", "permissions: write-all", 1)
    finding, = findings(analyze(added(text)), "CICD-003")
    assert finding.severity == "high"


def test_later_execution_with_secret_is_not_hidden_by_earlier_sink():
    text = workflow(checkout() + "      - run: npm ci\n      - run: npm test\n"
                    "        env: {TOKEN: '${{ secrets.KEY }}'}", event="pull_request_target")
    finding, = findings(analyze(added(text)), "CICD-003")
    assert finding.severity == "critical"
    assert any(e.line_start == 12 for e in finding.evidence)


def test_checkout_state_does_not_cross_jobs():
    text = workflow(checkout(), event="pull_request_target")
    text += "\n  other:\n    runs-on: ubuntu-latest\n    steps:\n      - run: npm test"
    finding, = findings(analyze(added(text)), "CICD-003")
    assert finding.severity == "medium"


def test_trusted_checkout_resets_active_content():
    text = workflow(checkout() + f"      - uses: actions/checkout@{SHA}\n      - run: npm test",
                    event="pull_request_target")
    finding, = findings(analyze(added(text)), "CICD-003")
    assert finding.severity == "medium"


@pytest.mark.parametrize("extra", ["        working-directory: elsewhere\n", ""])
def test_custom_checkout_path_does_not_prove_execution(extra):
    output = analyze(added(workflow(checkout(path="src") + "      - run: npm test\n" + extra,
                                    event="pull_request_target")))
    assert output.status == "partial"
    assert findings(output, "CICD-003")[0].severity == "medium"


def test_workflow_run_explicit_head_checkout():
    output = analyze(added(workflow(checkout("github.event.workflow_run.head_sha") + "      - run: npm test",
                                    event="{workflow_run: {workflows: [CI], types: [completed]}}")))
    finding, = findings(output, "CICD-003")
    assert finding.severity == "high"
    assert any("upstream" in u for u in finding.uncertainty)


def test_artifact_name_is_not_proof_of_untrusted_content():
    output = analyze(added(workflow(f"      - uses: actions/download-artifact@{SHA}\n"
                                    "        with: {name: pr-build}\n      - run: ./build.sh",
                                    event="workflow_run")))
    assert output.status == "partial"
    assert not findings(output, "CICD-003")
    assert "artifact provenance" in output.error_message


@pytest.mark.parametrize("expression", ["github.head_ref", "github.event.pull_request.title",
                                        "github.event.issue.body", "github.event.comment.body"])
def test_direct_shell_interpolation(expression):
    text = workflow(f"      - run: |\n          echo \"${{{{ {expression} }}}}\"",
                    event="pull_request_target")
    finding, = findings(analyze(added(text)), "CICD-003")
    assert finding.subject.key == "jobs/test/steps/index/0/run"
    assert finding.severity == "high"


def test_environment_transport_and_trusted_context():
    text = workflow("      - run: echo \"$TITLE\"\n"
                    "        env: {TITLE: '${{ github.event.pull_request.title }}'}\n"
                    "      - run: echo '${{ github.sha }}'")
    assert analyze(added(text)).findings == []


def test_checks_continue_after_execution():
    text = workflow(checkout() + "      - run: npm test\n      - uses: owner/repo@v1",
                    event="pull_request_target")
    output = analyze(added(text))
    assert len(findings(output, "CICD-002")) == 1
    assert len(findings(output, "CICD-003")) == 1


def test_identity_is_distinct_and_stable_under_line_shift_and_ref_update():
    text = workflow("      - uses: owner/repo@v1\n      - uses: owner/repo@v1\n"
                    "      - id: special\n        uses: owner/repo@v1")
    first = analyze(added(text))
    shifted = analyze(added("# comment\n" + text.replace("@v1", "@main")))
    assert len({f.id for f in first.findings}) == 3
    assert [f.id for f in first.findings] == [f.id for f in shifted.findings]
    assert first.model_dump() == analyze(added(text)).model_dump()
    assert AgentOutput.model_validate(first.model_dump()) == first


def test_same_action_in_different_jobs_has_distinct_subjects():
    text = workflow("      - uses: owner/repo@v1")
    text += "\n  other:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: owner/repo@v1"
    assert len({f.id for f in analyze(added(text)).findings}) == 2


def test_workflow_default_shell_prevents_unsupported_execution_claim():
    text = workflow(checkout() + "      - run: npm test", event="pull_request_target")
    text = "defaults: {run: {shell: python}}\n" + text
    output = analyze(added(text))
    assert output.status == "partial"
    assert findings(output, "CICD-003")[0].severity == "medium"


def test_no_input_mutation():
    file = added(workflow("      - uses: owner/repo@v1"))
    before = file.model_dump()
    analyze(file)
    assert file.model_dump() == before


EVALUATION = Path(__file__).resolve().parents[3] / "evaluation"


@pytest.mark.skipif(not EVALUATION.exists(), reason="evaluation/ absent from backend-only image")
@pytest.mark.parametrize("fixture", sorted(EVALUATION.glob("fixtures/*/cicd-*.json")), ids=lambda p: p.stem)
def test_labeled_cicd_fixtures(fixture):
    payload = json.loads(fixture.read_text())
    output = run(AgentInput(pr_number=payload["pr_number"], commit_sha=payload["head_sha"],
                            repo_url=payload["repository"]["url"], changed_files=payload["files_changed"]))
    expected = json.loads((EVALUATION / "expected-findings" / fixture.name).read_text())["findings"]
    # Check exact matching fields AND rule IDs, stable subjects, impact and review.
    def signature(f):
        return (f["agent"], f["check_id"], f["subject"], f["title"], f["severity"],
                f["requires_human_review"],
                sorted({(e["line_start"], e.get("line_end")) for e in f["evidence"]}))
    assert [signature(f.model_dump()) for f in output.findings] == [signature(f) for f in expected]
    assert output.status == ("partial" if payload["files_changed"][0]["status"] == "modified" else "success")
