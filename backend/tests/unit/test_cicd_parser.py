"""Diff boundaries, YAML safety and truthful failure reporting."""

import pytest
import yaml

from app.agents.cicd.parser import mapping, parse_patch
from app.schemas import ChangedFile
from tests.unit.test_cicd_checks import PATH, added, analyze, workflow


def fragment(patch, **kwargs):
    return ChangedFile(path=kwargs.pop("path", PATH), status=kwargs.pop("status", "modified"),
                       additions=1, deletions=1, patch=patch, **kwargs)


def test_on_key_and_loader_are_scoped():
    source, = parse_patch(added("on: pull_request\njobs: {}"))
    assert "on" in mapping(source.root)
    assert True in yaml.safe_load("on: push")  # No global resolver mutation.


def test_separate_hunks_retain_real_coordinates():
    file = fragment("@@ -49 +50 @@\n-      - uses: owner/repo@old\n+      - uses: owner/repo@main\n"
                    "@@ -80 +81 @@\n-      - uses: other/repo@old\n+      - uses: other/repo@v1\n"
                    "\\ No newline at end of file")
    output = analyze(file)
    assert output.status == "partial"
    assert [f.evidence[0].line_start for f in output.findings] == [50, 81]
    assert len({f.id for f in output.findings}) == 2
    assert all(f.severity == "medium" for f in output.findings)


def test_context_and_removed_risks_not_reported():
    output = analyze(fragment("@@ -50,2 +50,2 @@\n       - uses: owner/repo@main\n"
                              "-      - uses: other/repo@v1\n+      - run: echo safe\n"))
    assert output.status == "partial"
    assert output.findings == []


@pytest.mark.parametrize("patch", [None, "", "@@ -0,0 +1,3 @@\n+on: push", "garbage"])
def test_unusable_patches_fail(patch):
    output = analyze(fragment(patch))
    assert output.status == "failure"
    assert output.error_message


@pytest.mark.parametrize("text", [
    "on: [", "jobs: []", "jobs: {test: nope}",
    "permissions: read-all\npermissions: write-all", "jobs: &jobs {}", "jobs: *jobs",
    "jobs: !!python/object/apply:os.system ['echo never']", "permissions: '${{ inputs.permissions }}'",
    "permissions: {contents: '${{ inputs.permission }}'}",
    "jobs:\n  test:\n    steps: {uses: owner/repo@main}",
])
def test_ambiguous_or_unsupported_yaml_fails(text):
    output = analyze(added(text))
    assert output.status == "failure"
    assert output.error_message


def test_malformed_file_preserves_other_findings():
    good = added(workflow("      - uses: owner/repo@main"))
    bad = added("jobs: [", path=".github/workflows/bad.yaml")
    output = analyze(good, bad)
    assert output.status == "partial"
    assert len(output.findings) == 1
    assert "bad.yaml" in output.error_message


@pytest.mark.parametrize("path,status", [("README.md", "modified"),
                                          (".github/workflows/sub/file.yml", "modified"),
                                          (PATH, "removed")])
def test_no_active_workflows_is_success(path, status):
    output = analyze(fragment(None, path=path, status=status))
    assert output.status == "success"
    assert not output.findings


def test_rename_and_yaml_extension_use_current_path():
    output = analyze(fragment("@@ -1 +1 @@\n-on: push\n+on: pull_request", status="renamed",
                              path=".github/workflows/new.yaml", previous_path=PATH))
    assert output.status == "partial"
    assert not output.findings


def test_block_scalar_contents_are_not_declarations():
    output = analyze(added(workflow("      - run: |\n          uses: owner/repo@main\n"
                                    "          permissions: write-all")))
    assert output.status == "success"
    assert not output.findings


def test_repeated_actions_in_separate_hunks_do_not_collapse():
    output = analyze(fragment("@@ -10 +10 @@\n-  - uses: owner/repo@v1\n+  - uses: owner/repo@v2\n"
                              "@@ -90 +90 @@\n-  - uses: owner/repo@v1\n+  - uses: owner/repo@v2"))
    assert len({f.id for f in output.findings}) == 2


def test_deleted_only_hunk_does_not_emit_removed_risk():
    output = analyze(fragment("@@ -50 +49,0 @@\n-      - uses: owner/repo@v1"))
    assert output.findings == []
    assert output.status == "failure"  # No surviving text to analyze.


def test_unchanged_permission_map_is_not_marked_changed_by_following_line():
    output = analyze(fragment("@@ -1,3 +1,3 @@\n permissions:\n   contents: write\n"
                              "-name: old\n+name: new"))
    assert output.status == "partial"
    assert output.findings == []


def test_indented_permission_fragment_does_not_invent_workflow_scope():
    output = analyze(fragment("@@ -50 +50 @@\n-    permissions: read-all\n+    permissions: write-all"))
    assert output.status == "partial"
    assert output.findings == []  # Job identity is outside the observed hunk.


def test_yaml_extension_findings_reference_current_path():
    file = added(workflow("      - uses: owner/repo@v1"), path=".github/workflows/test.yaml")
    finding, = analyze(file).findings
    assert finding.subject.file_path == ".github/workflows/test.yaml"
    assert finding.evidence[0].file_path == finding.subject.file_path


def test_duplicate_step_ids_are_rejected():
    text = workflow("      - id: same\n        uses: owner/repo@v1\n"
                    "      - id: same\n        uses: owner/repo@v2")
    assert analyze(added(text)).status == "failure"
