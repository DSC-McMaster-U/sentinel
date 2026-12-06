"""Deterministic npm findings backed by the reviewed diff and bundled sources."""

import json
import re
from collections.abc import Iterator
from operator import eq, ge, gt, le, lt
from pathlib import Path, PurePosixPath
from typing import Literal

from app.schemas import (
    AgentInput,
    AgentOutput,
    Evidence,
    FindingSubject,
    SecurityFinding,
)

from .patch import (
    LockEntry,
    PatchLine,
    lock_entries,
    lock_indent,
    manifest_dependencies,
    manifest_indent,
    parse_hunks,
    root_dependency_sections,
)

AGENT_NAME = "dependency"
_DATA = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
_RELEASE = r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
_VERSION = re.compile(rf"{_RELEASE}(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?")
_COMPARATOR = re.compile(rf"(<=|>=|<|>|=)?\s*{_RELEASE}")
_OPERATORS = {None: eq, "=": eq, ">": gt, ">=": ge, "<": lt, "<=": le}
_UNKNOWN_SECTION = "Dependency section not visible in the diff."


def _precedence(parts: tuple[str, ...]) -> tuple[tuple[int, str], ...]:
    return tuple((len(part), part) for part in parts)


def matches_range(version: str, affected_range: str) -> bool:
    """Match stable SemVer releases against the curated comma-separated bounds.

    Every bound is parsed before comparing, so an unsupported one always raises.
    """
    bounds = []
    for bound in affected_range.split(","):
        comparator = _COMPARATOR.fullmatch(bound.strip())
        if not comparator:
            raise ValueError(f"unsupported advisory bound {bound!r}")
        operator, *parts = comparator.groups()
        bounds.append((_OPERATORS[operator], _precedence(tuple(parts))))
    match = _VERSION.fullmatch(version)
    if not match:
        return False
    release = _precedence(match.groups())
    return all(compare(release, bound) for compare, bound in bounds)


# Fail at import (and so in CI) rather than mid-review on a bad curated range.
for _advisory in _DATA["advisories"]:
    matches_range("0.0.0", _advisory["affected_range"])


def _finding(
    evidence: Evidence,
    subject_key: str,
    check_id: str,
    *,
    title: str,
    severity: Literal["critical", "high", "medium", "low"],
    recommendation: str,
    uncertainty: str,
    confidence: float = 1.0,
) -> SecurityFinding:
    return SecurityFinding(
        agent=AGENT_NAME,
        check_id=check_id,
        subject=FindingSubject(file_path=evidence.file_path, key=subject_key),
        title=title,
        description=evidence.observation,
        severity=severity,
        recommendation=recommendation,
        evidence=[evidence],
        confidence=confidence,
        uncertainty=[uncertainty],
        requires_human_review=True,
    )


def _evidence(path: str, line: PatchLine, observation: str) -> Evidence:
    return Evidence(
        file_path=path,
        line_start=line.number,
        line_end=line.number,
        observation=observation,
    )


def _compromised(
    path: str, key: str, release: str, line: PatchLine, section_unknown: bool = False
) -> SecurityFinding:
    source = _DATA["compromised"][release]
    observation = f"The diff selects {release}, a release with a documented malicious install hook. {source}"
    finding = _finding(
        _evidence(path, line, observation),
        key,
        "DEP-002",
        title=f"DEP-002: Compromised npm release {release}",
        severity="critical",
        recommendation="Select a verified unaffected version. If the release was installed, assess potential execution and credential exposure.",
        uncertainty="Artifact provenance and whether installation occurred are unknown.",
    )
    if section_unknown:
        finding.uncertainty.append(_UNKNOWN_SECTION)
    return finding


def _manifest_findings(
    path: str,
    declarations: Iterator[tuple[str | None, str, str, PatchLine]],
    section_hints: dict[tuple[str, str], set[str]],
    declared_compromises: set[str],
) -> Iterator[SecurityFinding]:
    for section, name, spec, line in declarations:
        hints = section_hints.get((name, spec), set())
        if section is None and len(hints) == 1:
            section = next(iter(hints))
        key = f"{section or 'dependencies'}/{name}"
        if record := _DATA["typosquats"].get(name):
            official = record["official"]
            declaration = (
                f"{section} declares" if section else "The manifest diff shows"
            )
            observation = (
                f"{declaration} {name!r} at {spec!r}. "
                f"The bundled incident record identifies it as a lookalike of {official}. "
                f"{record['source']}"
            )
            finding = _finding(
                _evidence(path, line, observation),
                key,
                "DEP-001",
                title=f"DEP-001: Known npm lookalike {name} resembles {official}",
                severity="medium",
                recommendation=f"Verify the intended package and use the official {official} distribution if that is the project you need.",
                uncertainty="The diff cannot establish the author's intent or current package behavior.",
                confidence=0.95,
            )
            if section is None:
                finding.uncertainty.append(_UNKNOWN_SECTION)
            yield finding
        release = f"{name}@{spec}"
        if release in _DATA["compromised"]:
            declared_compromises.add(release)
            yield _compromised(
                path, key, release, line, section_unknown=section is None
            )


def _lock_findings(
    path: str, entry: LockEntry, declared_compromises: set[str]
) -> Iterator[SecurityFinding]:
    name = entry.name
    package_key = f"packages/{entry.path}"
    _, actual_name = entry.fields.get("name", (None, name))
    _, link = entry.fields.get("link", (None, False))
    if actual_name != name or link is True:
        return

    version_line, version = entry.fields.get("version", (None, None))
    hook_line, has_hook = entry.fields.get("hasInstallScript", (None, False))
    new_entry = entry.heading if entry.heading.added else None
    version_change = version_line if version_line and version_line.added else None
    hook_change = hook_line if hook_line and hook_line.added else None
    version_evidence = version_change or new_entry
    hook_evidence = hook_change or new_entry
    changed_line = version_change or hook_evidence
    if changed_line is None:
        return

    release = f"{name}@{version}"
    if release in _DATA["compromised"]:
        same_root_release = (
            entry.path == f"node_modules/{name}" and release in declared_compromises
        )
        if not same_root_release:
            yield _compromised(path, package_key, release, changed_line)
    elif has_hook is True and hook_evidence:
        yield _finding(
            _evidence(
                path,
                hook_evidence,
                f"The lockfile records hasInstallScript: true for {name}.",
            ),
            package_key,
            "DEP-002",
            title=f"DEP-002: npm install hook declared for {name}",
            severity="low",
            recommendation="Review the package's install hook and the code it invokes before merging.",
            uncertainty="The diff does not expose the hook's behavior.",
        )

    if version_evidence is None or not isinstance(version, str):
        return
    for advisory in _DATA["advisories"]:
        if name != advisory["package"] or not matches_range(
            version, advisory["affected_range"]
        ):
            continue
        advisory_id, cve = advisory["id"], advisory["cve"]
        observation = (
            f"The lockfile resolves {name} to {version}, within the affected range "
            f"{advisory['affected_range']} for {advisory_id} ({cve}). {advisory['source']}"
        )
        yield _finding(
            _evidence(path, version_evidence, observation),
            f"{package_key}/advisories/{advisory_id}",
            "DEP-003",
            title=f"DEP-003: {name} {version} is affected by {cve}",
            severity=advisory["severity"],
            recommendation=f"Use a release outside the affected range. Version {advisory['fixed_version']} fixes this advisory. Check other advisories before choosing a target.",
            uncertainty="Runtime exposure and exploitability depend on how the application uses the package.",
            confidence=0.99,
        )


def run_checks(agent_input: AgentInput) -> AgentOutput:
    findings: dict[str, SecurityFinding] = {}
    errors = []
    manifests: dict[PurePosixPath, list[tuple[str | None, str, str, PatchLine]]] = {}
    locks: dict[PurePosixPath, list[LockEntry]] = {}
    hints: dict[PurePosixPath, dict[tuple[str, str], set[str]]] = {}
    declared_compromises: dict[PurePosixPath, set[str]] = {}
    for file in agent_input.changed_files:
        path = PurePosixPath(file.path)
        if path.name not in {"package.json", "package-lock.json"}:
            continue
        if file.status in {"removed", "unchanged"}:
            continue
        if not file.patch:
            errors.append(f"{file.path}: missing patch")
            continue
        try:
            hunks = parse_hunks(file.patch)
            chunks = [hunk.lines for hunk in hunks]
            if path.name == "package.json":
                unit = manifest_indent(chunks)
                manifests[path] = [
                    dep
                    for chunk in chunks
                    for dep in manifest_dependencies(chunk, unit)
                ]
            else:
                unit = lock_indent(chunks)
                root_sections: dict[tuple[str, str], set[str]] = {}
                for chunk in chunks:
                    for name, spec, section in root_dependency_sections(chunk, unit):
                        root_sections.setdefault((name, spec), set()).add(section)
                old_unit = lock_indent([hunk.old for hunk in hunks])
                locks[path] = [
                    entry
                    for hunk in hunks
                    for entry in lock_entries(hunk, unit, old_unit)
                ]
                hints[path.parent] = root_sections
        except ValueError as error:
            errors.append(f"{file.path}: {error}")

    for path, declarations in manifests.items():
        for finding in _manifest_findings(
            str(path),
            iter(declarations),
            hints.get(path.parent, {}),
            declared_compromises.setdefault(path.parent, set()),
        ):
            findings.setdefault(finding.id, finding)
    for path, entries in locks.items():
        for entry in entries:
            for finding in _lock_findings(
                str(path), entry, declared_compromises.get(path.parent, set())
            ):
                findings.setdefault(finding.id, finding)

    return AgentOutput(
        agent_name=AGENT_NAME,
        findings=list(findings.values()),
        status="partial" if errors else "success",
        error_message="; ".join(errors) if errors else None,
    )
