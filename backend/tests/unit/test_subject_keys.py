"""Representative subject keys for the initial checks (#36); see CONTRACTS.md."""

import re
from pathlib import Path

import pytest

from app.schemas import FindingSubject, SecurityFinding

CONTRACTS = Path(__file__).resolve().parents[3] / "docs" / "architecture" / "CONTRACTS.md"
WORKFLOW = ".github/workflows/ci.yml"

# (agent, check_id, file_path, key, key shape documented in CONTRACTS.md)
EXAMPLES = [
    ("dependency", "DEP-001", "package.json", "dependencies/lodash",
     "<section>/<package>"),
    ("dependency", "DEP-001", "package.json", "devDependencies/@scope/name",
     "<section>/<package>"),
    ("dependency", "DEP-002", "package.json", "overrides/eslint-scope",
     "<section>/<package>"),
    ("dependency", "DEP-002", "package-lock.json",
     "packages/node_modules/@scope/pkg", "packages/<lockfile entry>"),
    ("dependency", "DEP-003", "package-lock.json",
     "packages/node_modules/fast-xml-parser/advisories/GHSA-6w63-h3fj-q4vw",
     "<package key>/advisories/<GHSA id>"),
    ("cicd", "CICD-001", WORKFLOW, "permissions", "`permissions`"),
    ("cicd", "CICD-001", WORKFLOW, "jobs/build/permissions", "jobs/<job id>/permissions"),
    ("cicd", "CICD-002", WORKFLOW, "jobs/build/steps/id/checkout/uses",
     "jobs/<job id>/steps/id/<step id>/uses"),
    ("cicd", "CICD-002", WORKFLOW, "jobs/build/steps/index/0/uses",
     "jobs/<job id>/steps/index/<n>/uses"),
    ("cicd", "CICD-002", WORKFLOW, "jobs/call/uses", "jobs/<job id>/uses"),
    ("cicd", "CICD-002", WORKFLOW, "fragment/uses/actions/checkout/0",
     "fragment/uses/<action>/<n>"),
    ("cicd", "CICD-003", WORKFLOW, "jobs/preview", "`jobs/<job id>`"),
    ("cicd", "CICD-003", WORKFLOW, "jobs/comment/steps/index/0/run",
     "jobs/<job id>/steps/index/<n>/run"),
]


def make_finding(agent, check_id, file_path, key, **overrides):
    payload = {
        "agent": agent,
        "check_id": check_id,
        "subject": {"file_path": file_path, "key": key},
        "title": "Finding",
        "description": "Description.",
        "severity": "medium",
        "recommendation": "Fix it.",
        "evidence": [{"file_path": file_path, "line_start": 3, "observation": "Seen."}],
        "confidence": 0.8,
        "uncertainty": [],
        "requires_human_review": False,
        **overrides,
    }
    return SecurityFinding.model_validate(payload)


def finding_id(agent, check_id, file_path, key):
    return make_finding(agent, check_id, file_path, key).id


@pytest.mark.parametrize(("agent", "check_id", "file_path", "key", "shape"), EXAMPLES)
def test_example_keys_follow_format_rules(agent, check_id, file_path, key, shape):
    subject = FindingSubject(file_path=file_path, key=key)

    assert re.fullmatch(r"[^/\s]+(/[^/\s]+)*", subject.key)
    assert not file_path.startswith(("/", "./")) and "\\" not in file_path
    assert not re.search(r"\d+\.\d+\.\d+|line", key)


def test_example_identities_are_distinct():
    ids = [finding_id(a, c, f, k) for a, c, f, k, _ in EXAMPLES]

    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize(("agent", "check_id", "file_path", "key", "shape"), EXAMPLES)
def test_identity_survives_rewording_line_moves_and_severity(agent, check_id, file_path, key, shape):
    original = make_finding(agent, check_id, file_path, key)
    revised = make_finding(
        agent, check_id, file_path, key,
        title="Reworded", description="New text.", severity="high",
        evidence=[{"file_path": file_path, "line_start": 40, "observation": "Moved."}],
    )

    assert original.id == revised.id


@pytest.mark.parametrize(("first", "second"), [
    (("DEP-001", "package.json", "dependencies/lodash"),
     ("DEP-001", "package.json", "dependencies/express")),
    (("DEP-001", "package.json", "dependencies/lodash"),
     ("DEP-001", "package.json", "devDependencies/lodash")),
    (("DEP-001", "package.json", "dependencies/lodash"),
     ("DEP-001", "web/package.json", "dependencies/lodash")),
    (("DEP-003", "package-lock.json", "packages/node_modules/a/advisories/GHSA-aaaa-bbbb-cccc"),
     ("DEP-003", "package-lock.json", "packages/node_modules/a/advisories/GHSA-dddd-eeee-ffff")),
    (("CICD-001", WORKFLOW, "permissions"), ("CICD-001", WORKFLOW, "jobs/build/permissions")),
    (("CICD-002", WORKFLOW, "jobs/build/steps/index/0/uses"),
     ("CICD-002", WORKFLOW, "jobs/build/steps/index/1/uses")),
    (("CICD-002", WORKFLOW, "jobs/build/steps/index/0/uses"),
     ("CICD-002", WORKFLOW, "jobs/test/steps/index/0/uses")),
    (("CICD-003", WORKFLOW, "jobs/build"), ("CICD-002", WORKFLOW, "jobs/build")),
])
def test_distinct_logical_findings_get_distinct_identities(first, second):
    agent = "cicd" if first[0].startswith("CICD") else "dependency"

    assert finding_id(agent, *first) != finding_id(agent, *second)


def test_documented_key_shapes_match_examples():
    contracts = CONTRACTS.read_text(encoding="utf-8")

    for *_, shape in EXAMPLES:
        assert shape in contracts, f"CONTRACTS.md does not document {shape}"
