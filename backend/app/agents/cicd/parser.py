"""Read only observed new-side diff text; never fetch or execute workflow code."""

import re
import textwrap
from dataclasses import dataclass

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from app.schemas import ChangedFile

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class UnsupportedWorkflow(ValueError):
    """Input cannot be interpreted without guessing missing/ambiguous structure."""


@dataclass
class Source:
    root: MappingNode | SequenceNode
    start: int
    added: set[int]
    complete: bool
    workflow_root: bool

    def line(self, node):
        return self.start + node.start_mark.line

    def changed(self, node):
        end = self.start + node.end_mark.line
        if node.end_mark.column == 0:
            end -= 1
        return any(
            line in self.added
            for line in range(self.line(node), end + 1)
        )


def scalar(node):
    return node.value if isinstance(node, ScalarNode) else ""


def mapping(node):
    return {scalar(k): v for k, v in node.value} if isinstance(node, MappingNode) else {}


def sequence(node):
    return node.value if isinstance(node, SequenceNode) else []


def walk(node):
    if node is None:
        return
    yield node
    if isinstance(node, MappingNode):
        for _, value in node.value:
            yield from walk(value)
    elif isinstance(node, SequenceNode):
        for value in node.value:
            yield from walk(value)


def compose(text):
    # BaseLoader keeps every scalar a string (including GitHub's `on` key).
    # Composition produces syntax nodes with marks, and invokes no constructors.
    for token in yaml.scan(text):
        if isinstance(token, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken,
                              yaml.tokens.TagToken)):
            raise UnsupportedWorkflow("anchors, aliases and explicit tags are unsupported")
    root = yaml.compose(text, Loader=yaml.BaseLoader)
    if not isinstance(root, (MappingNode, SequenceNode)):
        raise UnsupportedWorkflow("expected a workflow mapping or steps fragment")
    for node in walk(root):
        if isinstance(node, MappingNode):
            keys = [scalar(k) for k, _ in node.value]
            if any(not isinstance(k, ScalarNode) for k, _ in node.value):
                raise UnsupportedWorkflow("non-scalar mapping key")
            if len(keys) != len(set(keys)) or "<<" in keys:
                raise UnsupportedWorkflow("duplicate keys or merge keys are unsupported")
    return root


def parse_patch(file: ChangedFile) -> list[Source]:
    if not file.patch:
        raise UnsupportedWorkflow("missing patch")
    hunks = []
    current = None
    old_seen = new_seen = 0
    old_count = new_count = 0
    for line in file.patch.splitlines():
        header = HUNK.match(line)
        if header:
            if current is not None and (old_seen != old_count or new_seen != new_count):
                raise UnsupportedWorkflow("truncated hunk")
            _old_start, old_count, new_start, new_count = header.groups()
            old_count = int(old_count) if old_count is not None else 1
            new_count = int(new_count) if new_count is not None else 1
            current = (int(new_start), [], set())
            hunks.append(current)
            old_seen = new_seen = 0
        elif line == "\\ No newline at end of file":
            continue
        elif current is not None and line[:1] in (" ", "+", "-"):
            if line[0] != "+":
                old_seen += 1
            if line[0] != "-":
                if line[0] == "+":
                    current[2].add(current[0] + new_seen)
                current[1].append(line[1:])
                new_seen += 1
        else:
            raise UnsupportedWorkflow("invalid unified diff")
    if current is None or old_seen != old_count or new_seen != new_count:
        raise UnsupportedWorkflow("missing or truncated hunk")
    complete = (
        file.status.value == "added" and len(hunks) == 1 and hunks[0][0] == 1
        and old_count == 0 and file.deletions == 0
        and file.additions == len(hunks[0][1]) == len(hunks[0][2])
    )
    sources = []
    previous_end = 0
    for start, lines, added in hunks:
        if start <= previous_end:
            raise UnsupportedWorkflow("overlapping or unordered hunks")
        previous_end = start + len(lines) - 1
        if not lines:
            continue
        text = "\n".join(lines)
        # Dedent each fragment separately; never join across missing source lines.
        root = compose(text if complete else textwrap.dedent(text))
        if complete and not isinstance(root, MappingNode):
            raise UnsupportedWorkflow("workflow root must be a mapping")
        first_line = lines[root.start_mark.line]
        at_column_zero = len(first_line) == len(first_line.lstrip())
        sources.append(Source(root, start, added, complete, complete or at_column_zero))
    return sources
