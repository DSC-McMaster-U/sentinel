"""Deterministic GitHub Actions security checks for issue #16."""

import re

import yaml

from app.schemas import AgentInput, AgentOutput

from .checks import check_source
from .parser import UnsupportedWorkflow, parse_patch

WORKFLOW = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")


def run(agent_input: AgentInput) -> AgentOutput:
    findings = []
    errors = []
    processed = 0
    for file in agent_input.changed_files:
        if not WORKFLOW.fullmatch(file.path) or file.status.value == "removed":
            continue
        try:
            sources = parse_patch(file)
            fragment_counts = {}
            for source in sources:
                result, limitations = check_source(source, file.path, fragment_counts)
                findings.extend(result)
                processed += 1
                errors.extend(f"{file.path}: {message}" for message in limitations)
            if not sources or any(not s.complete for s in sources):
                errors.append(f"{file.path}: partial diff; workflow context is incomplete")
        except (UnsupportedWorkflow, yaml.YAMLError, RecursionError) as error:
            errors.append(f"{file.path}: {error}")
    status = "success" if not errors else "partial" if processed else "failure"
    return AgentOutput(
        agent_name="cicd", findings=findings, status=status,
        error_message="; ".join(dict.fromkeys(errors)) if errors else None,
    )
