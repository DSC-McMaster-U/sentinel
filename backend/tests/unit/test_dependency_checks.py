"""Exercise the dependency agent against the labelled npm cases and diff boundaries."""

import json
import sys
from pathlib import Path

import pytest

from app.agents.dependency import run
from app.agents.dependency.checks import matches_range
from app.schemas import AgentInput, ChangedFile, PullRequestInput, SecurityFinding

EVALUATION = Path(__file__).resolve().parents[3] / "evaluation"
if (EVALUATION / "scripts").is_dir():
    sys.path.insert(0, str(EVALUATION / "scripts"))
    from matching import compare_findings


def agent_input(*files: ChangedFile) -> AgentInput:
    return AgentInput(
        pr_number=1,
        commit_sha="head",
        repo_url="https://example.com/app",
        changed_files=list(files),
    )


def changed_file(path: str, patch: str | None) -> ChangedFile:
    return ChangedFile(
        path=path, status="modified", additions=1, deletions=1, patch=patch
    )


@pytest.mark.skipif(
    not EVALUATION.is_dir(), reason="evaluation fixtures are unavailable"
)
@pytest.mark.parametrize(
    "case",
    [
        "DEP-001-cross-env-risky",
        "DEP-001-cross-env-safe",
        "DEP-002-eslint-config-prettier-risky",
        "DEP-002-eslint-config-prettier-safe",
        "DEP-003-fast-xml-parser-risky",
        "DEP-003-fast-xml-parser-safe",
        "dep-new-package-install-script",
        "dep-lodash-patch-bump",
    ],
)
def test_labelled_dependency_cases(case):
    expected_doc = json.loads(
        (EVALUATION / "expected-findings" / f"{case}.json").read_text()
    )
    fixture = EVALUATION / "fixtures" / expected_doc["fixture"]
    pull_request = PullRequestInput.model_validate_json(fixture.read_text())
    expected = [
        SecurityFinding.model_validate(finding) for finding in expected_doc["findings"]
    ]

    output = run(agent_input(*pull_request.files_changed))

    assert output.status == "success", output.error_message
    result = compare_findings(expected, output.findings)
    assert result.passed, result
    for expected_finding, actual in result.matched:
        assert actual.check_id == expected_finding.check_id
        assert actual.subject == expected_finding.subject
        assert actual.severity == expected_finding.severity
        assert actual.requires_human_review == expected_finding.requires_human_review


@pytest.mark.parametrize("path", ["package.json", "package-lock.json"])
@pytest.mark.parametrize(
    "patch",
    [
        None,
        "broken patch",
        '@@ -0,0 +1,4 @@\n+{\n+  "dependencies": {"crossenv": "*"}\n+}',
    ],
)
def test_missing_and_malformed_patches_report_partial_without_findings(path, patch):
    output = run(agent_input(changed_file(path, patch)))
    assert output.status == "partial"
    assert path in output.error_message
    assert output.findings == []


def test_manifest_range_without_lockfile_produces_no_version_findings():
    patch = """@@ -1 +1,4 @@
-  "dependencies": {},
+  "dependencies": {
+    "fast-xml-parser": "^4.2.0",
+    "eslint-config-prettier": "^10.1.7"
+  },
"""
    output = run(agent_input(changed_file("package.json", patch)))
    assert output.status == "success"
    assert output.findings == []


@pytest.mark.parametrize(
    "entry_path",
    [
        "node_modules/fast-xml-parser",
        "node_modules/foo/node_modules/fast-xml-parser",
        "packages/app/node_modules/fast-xml-parser",
    ],
)
def test_lockfile_only_bump_uses_context_and_anchors_to_added_version(entry_path):
    patch = f"""@@ -80,5 +80,5 @@
     "{entry_path}": {{
-      "version": "4.1.2",
+      "version": "4.1.3",
       "dependencies": {{
         "strnum": "^1.0.5"
       }}
"""
    output = run(agent_input(changed_file("package-lock.json", patch)))

    assert output.status == "success"
    (finding,) = output.findings
    assert finding.check_id == "DEP-003"
    assert (
        finding.subject.key == f"packages/{entry_path}/advisories/GHSA-6w63-h3fj-q4vw"
    )
    assert finding.evidence[0].line_start == 81


def test_hook_only_change_uses_context_and_keeps_other_findings_on_partial():
    patch = """@@ -50,4 +50,4 @@
     "node_modules/@scope/pkg": {
       "version": "1.2.3",
-      "hasInstallScript": false
+      "hasInstallScript": true
     },
"""
    output = run(
        agent_input(
            changed_file("package.json", None), changed_file("package-lock.json", patch)
        )
    )

    assert output.status == "partial"
    (finding,) = output.findings
    assert finding.check_id == "DEP-002"
    assert finding.severity == "low"
    assert finding.subject.key == "packages/node_modules/@scope/pkg"
    assert finding.evidence[0].line_start == 52


def test_unchanged_hook_and_version_do_not_produce_findings():
    patch = """@@ -50,5 +50,5 @@
     "node_modules/fast-xml-parser": {
       "version": "4.2.3",
       "hasInstallScript": true,
-      "license": "old"
+      "license": "MIT"
     },
"""
    output = run(agent_input(changed_file("package-lock.json", patch)))
    assert output.status == "success"
    assert output.findings == []


@pytest.mark.parametrize(
    "patch",
    [
        """@@ -50,4 +50,4 @@
     "node_modules/esbuild": {
-      "version": "0.19.0",
+      "version": "0.19.1",
       "hasInstallScript": true
     },
""",
        """@@ -50,4 +50,4 @@
-    "node_modules/esbuild": {
-      "version": "0.19.0",
-      "hasInstallScript": true
-    },
+    "node_modules/esbuild": {
+      "version": "0.19.1",
+      "hasInstallScript": true
+    },
""",
        """@@ -50 +50 @@
-    "node_modules/esbuild": {"version": "0.19.0", "hasInstallScript": true},
+    "node_modules/esbuild": {"version": "0.19.1", "hasInstallScript": true},
""",
        """@@ -50,4 +50,4 @@
-    "node_modules/esbuild": {
-      "version": "0.19.0",
-      "hasInstallScript": true
-    },
+        "node_modules/esbuild": {
+            "version": "0.19.1",
+            "hasInstallScript": true
+        },
""",
    ],
)
def test_version_bump_with_unchanged_hook_does_not_produce_findings(patch):
    output = run(agent_input(changed_file("package-lock.json", patch)))
    assert output.status == "success"
    assert output.findings == []


def test_entry_split_across_lines_does_not_hide_other_findings():
    patch = """@@ -50,3 +50,4 @@
     "node_modules/a": {"version": "1.0.0",
       "license": "MIT"},
+    "node_modules/eslint-scope": {"version": "3.7.2"},
     "node_modules/b": {
"""
    output = run(agent_input(changed_file("package-lock.json", patch)))
    assert output.status == "success"
    (finding,) = output.findings
    assert finding.check_id == "DEP-002"
    assert finding.severity == "critical"
    assert finding.subject.key == "packages/node_modules/eslint-scope"


def test_new_nested_scoped_entry_with_hook_in_context_is_reported():
    patch = """@@ -50,4 +50,4 @@
-    "node_modules/old/node_modules/@scope/pkg": {
+    "node_modules/new/node_modules/@scope/pkg": {
       "version": "1.2.3",
       "hasInstallScript": true
     },
"""
    output = run(agent_input(changed_file("package-lock.json", patch)))
    assert output.status == "success"
    (finding,) = output.findings
    assert finding.check_id == "DEP-002"
    assert finding.severity == "low"
    assert finding.subject.key == "packages/node_modules/new/node_modules/@scope/pkg"
    assert finding.evidence[0].line_start == 50


def test_compromised_copies_in_distinct_install_paths_have_distinct_subjects():
    patch = """@@ -50 +50,3 @@
     "node_modules/eslint-scope": {"version": "3.7.1"},
+    "node_modules/foo/node_modules/eslint-scope": {"version": "3.7.2"},
+    "packages/app/node_modules/eslint-scope": {"version": "3.7.2"},
"""
    output = run(agent_input(changed_file("package-lock.json", patch)))
    assert output.status == "success"
    assert {finding.subject.key for finding in output.findings} == {
        "packages/node_modules/foo/node_modules/eslint-scope",
        "packages/packages/app/node_modules/eslint-scope",
    }
    assert len({finding.id for finding in output.findings}) == 2
    assert {finding.check_id for finding in output.findings} == {"DEP-002"}
    assert {finding.severity for finding in output.findings} == {"critical"}
    assert {finding.evidence[0].line_start for finding in output.findings} == {51, 52}


@pytest.mark.parametrize("spec", ["3.7.2", "^3.7.2"])
def test_known_compromised_lockfile_release_takes_precedence_over_hook(spec):
    manifest = f"""@@ -10,2 +10,3 @@
   "devDependencies": {{
+    "eslint-scope": "{spec}",
     "zod": "1.0.0"
"""
    lock = """@@ -50,4 +50,4 @@
     "node_modules/eslint-scope": {
-      "version": "3.7.1",
+      "version": "3.7.2",
       "hasInstallScript": true
     },
"""
    output = run(
        agent_input(
            changed_file("package-lock.json", lock),
            changed_file("package.json", manifest),
        )
    )

    assert output.status == "success"
    (finding,) = output.findings
    assert finding.check_id == "DEP-002"
    assert finding.severity == "critical"
    assert finding.evidence[0].file_path == (
        "package.json" if spec == "3.7.2" else "package-lock.json"
    )


def test_visible_scripts_and_other_sections_do_not_trigger_findings():
    patch = """@@ -25,5 +25,7 @@
   "scripts": {
+    "crossenv": "run-checks",
     "test": "npm test"
   },
   "config": {
+    "eslint-config-prettier": "10.1.7",
     "mode": "test"
"""
    output = run(agent_input(changed_file("package.json", patch)))
    assert output.status == "success"
    assert output.findings == []


def test_hunk_context_resets_and_unknown_sections_are_reported():
    patch = """@@ -5,2 +5,3 @@
   "devDependencies": {
+    "typescriptjs": "*",
     "typescript": "1.0.0",
@@ -30,1 +31,1 @@
-    "crossenv": "1.0.0",
+    "crossenv": "1.0.1",
\\ No newline at end of file
"""
    output = run(agent_input(changed_file("package.json", patch)))
    assert output.status == "success"
    first, second = output.findings
    assert first.subject.key == "devDependencies/typescriptjs"
    assert second.subject.key == "dependencies/crossenv"
    assert "Dependency section not visible in the diff." in second.uncertainty
    assert second.evidence[0].line_start == 31


def test_manifest_section_can_be_recovered_from_its_sibling_lockfile():
    manifest = """@@ -10 +10 @@
-    "crossenv": "1.0.0"
+    "crossenv": "1.0.1"
"""
    lock = """@@ -4,8 +4,8 @@
   "packages": {
     "": {
       "optionalDependencies": {
-        "crossenv": "1.0.0"
+        "crossenv": "1.0.1"
       }
     }
   }
 }
"""
    output = run(
        agent_input(
            changed_file("web/package.json", manifest),
            changed_file("web/package-lock.json", lock),
        )
    )
    assert output.status == "success"
    (finding,) = output.findings
    assert finding.subject.key == "optionalDependencies/crossenv"
    assert "Dependency section not visible in the diff." not in finding.uncertainty
    assert finding.evidence[0].line_start == 10


@pytest.mark.parametrize(
    ("version", "affected"),
    [
        ("4.1.2", False),
        ("4.1.3", True),
        ("4.2.3", True),
        ("4.2.4", False),
        ("4.10.0", False),
        ("4.2.3+build.1", True),
        ("4.2.4-rc.1", False),
        ("^4.2.0", False),
        ("4.02.3", False),
        ("latest", False),
    ],
)
def test_advisory_range_boundaries(version, affected):
    assert matches_range(version, ">=4.1.3, <4.2.4") is affected


@pytest.mark.parametrize("unit", ["  ", "    ", "\t"])
def test_manifest_indentation_is_read_from_the_visible_heading(unit):
    patch = (
        "@@ -8,3 +8,4 @@\n"
        f' {unit}"devDependencies": {{\n'
        f'+{unit * 2}"crossenv": "*",\n'
        f' {unit * 2}"zod": "1.0.0"\n'
        f" {unit}}}\n"
    )
    output = run(agent_input(changed_file("package.json", patch)))
    assert output.status == "success"
    (finding,) = output.findings
    assert finding.subject.key == "devDependencies/crossenv"
    assert finding.evidence[0].line_start == 9


@pytest.mark.parametrize("unit", ["  ", "    ", "\t"])
def test_lockfile_indentation_is_read_from_the_entry_heading(unit):
    patch = (
        "@@ -80,3 +80,3 @@\n"
        f' {unit * 2}"node_modules/fast-xml-parser": {{\n'
        f'-{unit * 3}"version": "4.1.2",\n'
        f'+{unit * 3}"version": "4.2.3",\n'
        f" {unit * 2}}},\n"
    )
    output = run(agent_input(changed_file("package-lock.json", patch)))
    assert output.status == "success"
    (finding,) = output.findings
    assert finding.check_id == "DEP-003"
    assert finding.evidence[0].line_start == 81


def test_four_space_sibling_sections_still_exclude_scripts():
    patch = """@@ -25,5 +25,7 @@
     "scripts": {
+        "crossenv": "run-checks",
         "test": "npm test"
     },
     "devDependencies": {
+        "crossenv": "*",
         "zod": "1.0.0"
"""
    output = run(agent_input(changed_file("package.json", patch)))
    (finding,) = output.findings
    assert finding.subject.key == "devDependencies/crossenv"
    assert finding.evidence[0].line_start == 30


def test_compromised_release_pinned_in_overrides_is_reported():
    patch = """@@ -8,3 +8,4 @@
   "overrides": {
+    "eslint-scope": "3.7.2",
     "zod": "1.0.0"
   }
"""
    output = run(agent_input(changed_file("package.json", patch)))
    (finding,) = output.findings
    assert finding.check_id == "DEP-002"
    assert finding.subject.key == "overrides/eslint-scope"


@pytest.mark.parametrize("bound", ["<4.2.4-beta", ">=1.0.0 || <0.5.0", "~4.2"])
def test_unsupported_advisory_bounds_raise_even_after_a_failing_bound(bound):
    with pytest.raises(ValueError):
        matches_range("0.0.0", f"<0.0.0, {bound}")


def test_dependency_named_packages_does_not_set_lockfile_indentation():
    patch = """@@ -70,10 +70,10 @@
     "node_modules/a": {
       "version": "1.0.0",
       "dependencies": {
         "packages": "^1.0.0"
       }
     },
     "node_modules/fast-xml-parser": {
-      "version": "4.1.2",
+      "version": "4.2.3",
       "license": "MIT"
     },
"""
    output = run(agent_input(changed_file("package-lock.json", patch)))
    (finding,) = output.findings
    assert finding.check_id == "DEP-003"
    assert finding.evidence[0].line_start == 77


def test_nested_heading_does_not_set_indentation_within_the_same_hunk():
    patch = """@@ -9,7 +9,7 @@
     "a3": "1.0.0",
     "a4": "1.0.0",
     "a5": "1.0.0",
-    "crossenv": "1.0.0"
+    "crossenv": "1.0.1"
   },
   "fixtureOptions": {
     "dependencies": {
"""
    output = run(agent_input(changed_file("package.json", patch)))
    assert output.status == "success"
    (finding,) = output.findings
    assert finding.check_id == "DEP-001"
    assert finding.subject.key == "dependencies/crossenv"
    assert finding.evidence[0].line_start == 12
    assert "Dependency section not visible in the diff." in finding.uncertainty


def test_nested_heading_does_not_set_indentation_for_other_hunks():
    patch = """@@ -20,3 +20,3 @@
     "dependencies": {
-      "x": "1"
+      "x": "2"
     }
@@ -40,1 +40,1 @@
-    "crossenv": "1.0.0"
+    "crossenv": "1.0.1"
"""
    output = run(agent_input(changed_file("package.json", patch)))
    (finding,) = output.findings
    assert finding.check_id == "DEP-001"
    assert "Dependency section not visible in the diff." in finding.uncertainty
    assert finding.evidence[0].line_start == 40


@pytest.mark.parametrize(
    "patch",
    [
        """@@ -8,3 +8,4 @@
   "overrides": {
+    "eslint-scope@3.7.1": "3.7.2",
     "zod": "1.0.0"
   }
""",
        """@@ -8,1 +8,1 @@
-  "overrides": {},
+  "overrides": {"@scope/x@1": "1.0.0", "eslint-scope@^3": "3.7.2"},
""",
    ],
)
def test_version_qualified_override_selectors_are_matched_by_package_name(patch):
    output = run(agent_input(changed_file("package.json", patch)))
    (finding,) = output.findings
    assert finding.check_id == "DEP-002"
    assert finding.subject.key == "overrides/eslint-scope"
