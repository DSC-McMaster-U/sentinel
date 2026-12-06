"""Read npm metadata visible on the new side of a unified diff."""

import json
import re
from dataclasses import dataclass, field

_HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?")
_PROPERTY = re.compile(r'(?P<indent>[ \t]*)("(?:(?:\\.)|[^"\\])*")\s*:\s*(.+)')
_DEPENDENCY_SECTIONS = {
    "dependencies",
    "devDependencies",
    "optionalDependencies",
    "peerDependencies",
    "overrides",
}
# Object- or array-valued top-level package.json fields that reveal the indentation.
_MANIFEST_OBJECTS = _DEPENDENCY_SECTIONS | {
    "author",
    "bin",
    "bugs",
    "config",
    "directories",
    "engines",
    "exports",
    "files",
    "keywords",
    "peerDependenciesMeta",
    "publishConfig",
    "repository",
    "scripts",
    "workspaces",
}
_PACKAGE_NAME = r"(?:@[a-zA-Z0-9_.-]+/)?[a-zA-Z0-9_.-]+"
_MANIFEST_NAME = re.compile(_PACKAGE_NAME)
_LOCK_ENTRY = re.compile(rf"node_modules/({_PACKAGE_NAME})")


@dataclass(frozen=True)
class PatchLine:
    number: int
    content: str
    added: bool


@dataclass
class LockEntry:
    name: str
    fields: dict[str, tuple[PatchLine, str | bool]] = field(default_factory=dict)


def new_side(patch: str) -> list[list[PatchLine]]:
    """Validate hunk counts and return each hunk's new-file lines."""
    chunks: list[list[PatchLine]] = []
    old_left = new_left = line_number = 0
    saw_hunk = False
    for line in patch.removesuffix("\n").split("\n"):
        line = line.removesuffix("\r")
        if match := _HUNK.fullmatch(line):
            if old_left or new_left:
                raise ValueError("incomplete diff hunk")
            old_count, start, new_count = match.group(2, 3, 4)
            old_left = int(old_count) if old_count is not None else 1
            new_left = int(new_count) if new_count is not None else 1
            start = int(start)
            next_line = start if new_left else start + 1
            if (new_left and not start) or next_line < line_number:
                raise ValueError("invalid new-file hunk position")
            chunks.append([])
            line_number = next_line
            saw_hunk = True
            continue

        if not saw_hunk and line.startswith(("diff --git ", "index ", "--- ", "+++ ")):
            continue
        if line == r"\ No newline at end of file":
            continue
        prefix = line[:1]
        if not saw_hunk or prefix not in {" ", "+", "-"}:
            raise ValueError("invalid unified diff")
        if prefix != "+":
            old_left -= 1
        if prefix != "-":
            new_left -= 1
            chunks[-1].append(PatchLine(line_number, line[1:], prefix == "+"))
            line_number += 1
        if old_left < 0 or new_left < 0:
            raise ValueError("diff exceeds its hunk counts")

    if not saw_hunk or old_left or new_left:
        raise ValueError("missing or incomplete diff hunk")
    return chunks


def _property(line: PatchLine) -> tuple[str, str, str] | None:
    match = _PROPERTY.fullmatch(line.content.rstrip())
    if match:
        indent, key, value = match.groups()
        return indent, json.loads(key), value.removesuffix(",").rstrip()
    return None


def _scalar(value: str) -> str | bool | None:
    if value.startswith('"') or value in {"true", "false"}:
        return json.loads(value)
    return None


def _indent(line: PatchLine) -> str:
    return line.content[: len(line.content) - len(line.content.lstrip())]


def manifest_indent(chunks: list[list[PatchLine]]) -> str | None:
    """Return the package.json indentation unit when line 2 proves it, else None.

    Line 2 is always a top-level member. A field heading cannot prove that: it may
    be nested (e.g. config.dependencies), so headings only apply within their own
    hunk (see manifest_dependencies).
    """
    for lines in chunks:
        for line in lines:
            if line.number == 2 and (prop := _property(line)) and prop[0]:
                return prop[0]
    return None


def _heading_indent(lines: list[PatchLine]) -> str | None:
    """Use a visible field heading if no indented content sits shallower."""
    headings = [
        prop[0]
        for line in lines
        if (prop := _property(line))
        and prop[0]
        and prop[1] in _MANIFEST_OBJECTS
        and prop[2][:1] in {"{", "["}
    ]
    candidate = min(headings, key=len, default=None)
    if candidate and any(
        line.content.strip() and 0 < len(_indent(line)) < len(candidate)
        for line in lines
    ):
        # A shallower property or closing delimiter puts the heading inside another object.
        return None
    return candidate


def _selector_name(key: str) -> str:
    """Drop an override selector's version qualifier: eslint-scope@3.7.1 -> eslint-scope."""
    at = key.rfind("@")
    return key[:at] if at > 0 else key


def lock_indent(chunks: list[list[PatchLine]]) -> str | None:
    """Return one indentation level of a package-lock.json diff, or None if no anchor is visible.

    Only shapes that cannot occur nested count: line 2, a numeric lockfileVersion,
    and package entry headings. A key named "packages" can be a dependency name.
    """
    levels = []
    for lines in chunks:
        for line in lines:
            prop = _property(line)
            if not prop or not prop[0]:
                continue
            indent, key, value = prop
            if line.number == 2 or (key == "lockfileVersion" and value.isdigit()):
                levels.append(indent)
                continue
            # Package entries, including the root "" entry, sit two levels deep.
            half = len(indent) // 2
            if (
                (key == "" or _LOCK_ENTRY.fullmatch(key))
                and value == "{"
                and indent == indent[:half] * 2
            ):
                levels.append(indent[:half])
    return min(levels, key=len, default=None)


def manifest_dependencies(lines: list[PatchLine], unit: str | None):
    """Yield additions in dependency sections or with their heading out of view.

    unit is the file-wide unit from manifest_indent; without it, this hunk's own
    headings decide. With neither, any added nested string member is a candidate
    whose section is unknown.
    """
    if unit is None:
        unit = _heading_indent(lines)
    section = None
    heading_visible = False
    for line in lines:
        if unit is not None and line.content.strip() and len(_indent(line)) <= len(unit):
            section = None
            heading_visible = True
        prop = _property(line)
        if not prop:
            continue
        indent, name, value = prop
        if indent == unit and name in _DEPENDENCY_SECTIONS:
            if value == "{":
                section = name
            elif line.added and value.startswith("{"):
                for package, spec in json.loads(value).items():
                    if isinstance(spec, str):
                        if name == "overrides":
                            package = _selector_name(package)
                        yield name, package, spec, line
        elif (
            line.added
            and (indent == unit * 2 if unit is not None else bool(indent))
            and (section or not heading_visible)
            and isinstance(spec := _scalar(value), str)
        ):
            # Override keys (and unknown-section keys) may carry a version qualifier.
            if section in {"overrides", None}:
                name = _selector_name(name)
            if _MANIFEST_NAME.fullmatch(name):
                yield section, name, spec, line


def root_dependency_sections(lines: list[PatchLine], unit: str | None):
    """Yield visible declarations in the lockfile's root package entry."""
    if unit is None:
        return
    root_lines = []
    in_packages = True
    in_root = False
    for line in lines:
        indent = _indent(line)
        if line.content.strip() and len(indent) <= len(unit) * 2:
            in_root = False
        prop = _property(line)
        if prop and indent == unit:
            in_packages = prop[1:] == ("packages", "{")
        if prop and in_packages and indent == unit * 2:
            in_root = prop[1:] == ("", "{")
        if in_root and indent.startswith(unit * 3):
            # Treat context in the root entry as declarations too.
            root_lines.append(
                PatchLine(line.number, line.content[len(unit) * 2 :], added=True)
            )
    for section, name, spec, _ in manifest_dependencies(root_lines, unit):
        if section:
            yield name, spec, section


def lock_entries(lines: list[PatchLine], unit: str | None) -> list[LockEntry]:
    """Read top-level node_modules entries from the npm v2/v3 packages map."""
    if unit is None:
        return []
    entries = []
    entry = None
    in_packages = True  # A hunk may start inside the packages object.
    for line in lines:
        if line.content.strip() and len(_indent(line)) <= len(unit) * 2:
            entry = None
        prop = _property(line)
        if not prop:
            continue
        indent, key, value = prop
        if indent == unit:
            in_packages = key == "packages" and value == "{"
        elif in_packages and indent == unit * 2 and (match := _LOCK_ENTRY.fullmatch(key)):
            if value == "{":
                entry = LockEntry(match[1])
                entries.append(entry)
        elif (
            entry
            and indent == unit * 3
            and key in {"version", "hasInstallScript", "name", "link"}
            and (scalar := _scalar(value)) is not None
        ):
            entry.fields[key] = line, scalar
    return entries
