"""Small syntax-based checks; no action execution or inferred repository policy."""

import re

from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from app.schemas import Evidence, FindingSubject, SecurityFinding

from .parser import Source, UnsupportedWorkflow, mapping, scalar, sequence, walk

EXTERNAL = re.compile(r"[\w.-]+/[\w./-]+@([^\s]+)\Z")
SHA = re.compile(r"[0-9a-fA-F]{40}\Z")
SECRET = re.compile(r"\$\{\{\s*(?:secrets(?:\.|\[)|github\.token\b)")
PR_HEAD = re.compile(
    r"\$\{\{\s*(?:github\.event\.pull_request\.head\.(?:sha|ref)"
    r"|github\.head_ref|github\.event\.workflow_run\.head_sha)\s*\}\}"
)
INJECTION = re.compile(
    r"\$\{\{\s*github\.(?:head_ref|event\.pull_request\.(?:title|body|head\.ref)"
    r"|event\.issue\.(?:title|body)|event\.comment\.body)\s*\}\}"
)
EXECUTION = re.compile(
    r"(?:^|\n|&&|;)\s*(?:npm\s+(?:ci|install|test|run)\b"
    r"|(?:yarn|pnpm)\s+(?:install|test|run|build)\b"
    r"|python(?:3)?\s+(?:-m\s+(?:pip|pytest)\b|[\w./-]+\.py\b)"
    r"|pip(?:3)?\s+install\b|make(?=\s*(?:$|\n|&&|;)|\s+\w)"
    r"|(?:ba)?sh\s+[\w./][\w./-]*|\./[\w./-]+)"
)
POLICY = "Effective token permissions depend on repository policy and event restrictions."


def _evidence(source, path, node, observation):
    return Evidence(file_path=path, line_start=source.line(node), observation=observation)


def _finding(path, check, key, title, description, severity, recommendation,
             evidence, *, confidence=0.95, uncertainty=(), review=False):
    return SecurityFinding(
        agent="cicd", check_id=check,
        subject=FindingSubject(file_path=path, key=key), title=title,
        description=description, severity=severity, recommendation=recommendation,
        evidence=evidence, confidence=confidence, uncertainty=list(uncertainty),
        requires_human_review=review,
    )


def _writes(node):
    return scalar(node) == "write-all" or any(
        scalar(v) == "write" for v in mapping(node).values()
    )


def _secrets(node):
    return [n for n in walk(node) if isinstance(n, ScalarNode) and SECRET.search(n.value)]


def _has_credentials(permission, *contexts):
    return _writes(permission) or any(_secrets(context) for context in contexts)


def _events(node):
    if isinstance(node, MappingNode):
        return {scalar(k): k for k, _ in node.value}
    if isinstance(node, SequenceNode):
        return {scalar(n): n for n in node.value}
    return {scalar(node): node} if node else {}


def _privilege(source, path, trigger, permission, *contexts):
    evidence = []
    if trigger is not None:
        evidence.append(_evidence(source, path, trigger, "Privileged workflow event."))
    if _writes(permission):
        evidence.append(_evidence(source, path, permission, "Requested write token permissions."))
    for context in contexts:
        evidence.extend(_evidence(source, path, n, "Visible secret or token reference.")
                        for n in _secrets(context))
    return evidence


def _permission_finding(source, path, node, key, context):
    if node is None or not source.changed(node) or not _writes(node):
        return []
    scopes = [k for k, v in mapping(node).items() if scalar(v) == "write"]
    broad = scalar(node) == "write-all" or len(scopes) > 1
    if not broad:
        # Necessity is only judged for clear build/test jobs. A metadata labeler
        # and publishing/custom jobs do not become findings solely for writing.
        scripts = [scalar(mapping(n).get("run")) for n in walk(context)
                   if isinstance(n, MappingNode) and "run" in mapping(n)]
        build_only = scripts and all(EXECUTION.search(s) for s in scripts)
        if not build_only:
            return []
    exposed = _secrets(context) or any(
        PR_HEAD.search(scalar(n)) for n in walk(context) if isinstance(n, ScalarNode)
    )
    title = ("Workflow grants write-all token permissions" if scalar(node) == "write-all"
             else "Review explicit token write scopes")
    return [_finding(
        path, "CICD-001", key, title,
        f"{key} requests {scalar(node) or ', '.join(scopes)}; review the job's token needs.",
        ("high" if exposed else "medium") if broad else "low",
        "Declare a minimal permission map and grant write scopes only to jobs that need them.",
        [_evidence(source, path, node, "Observed requested token permissions.")],
        confidence=0.95 if broad else 0.7,
        uncertainty=[POLICY, "Fork pull_request tokens are normally restricted to read-only."]
        + ([] if broad else ["Write-scope necessity needs human review."]),
        review=not broad,
    )]


def _action_finding(source, path, use, key, privilege, incomplete=False):
    value = scalar(use)
    if use is None or not source.changed(use) or value.startswith(("./", "docker://")):
        return []
    match = EXTERNAL.fullmatch(value)
    if not match:
        raise UnsupportedWorkflow("unsupported external uses reference")
    if SHA.fullmatch(match[1]):
        return []
    return [_finding(
        path, "CICD-002", key, "External action is not pinned to a full commit SHA",
        f"{value} uses a tag, branch, or incomplete commit reference.",
        "high" if privilege else "medium",
        "Verify the upstream revision and pin the action or reusable workflow to its full commit SHA.",
        [_evidence(source, path, use, f"Observed uses: {value}."), *privilege],
        uncertainty=["SHA shape does not verify provenance or code safety."]
        + (["Workflow/job context is incomplete."] if incomplete else []),
        review=bool(privilege) or incomplete,
    )]


def _validate(root):
    """Reject shapes that would otherwise look like a successfully empty scan."""
    data = mapping(root)
    contexts = [data]
    fragment_steps = sequence(root) or sequence(data.get("steps"))
    contexts.extend(mapping(s) for s in fragment_steps)
    if "jobs" in data and not isinstance(data["jobs"], MappingNode):
        raise UnsupportedWorkflow("jobs must be a mapping")
    for job in mapping(data.get("jobs")).values():
        if not isinstance(job, MappingNode):
            raise UnsupportedWorkflow("job must be a mapping")
        jd = mapping(job)
        contexts.append(jd)
        if "steps" in jd and not isinstance(jd["steps"], SequenceNode):
            raise UnsupportedWorkflow("steps must be a sequence")
        ids = [scalar(mapping(s).get("id")) for s in sequence(jd.get("steps"))]
        ids = [i for i in ids if i]
        if len(ids) != len(set(ids)):
            raise UnsupportedWorkflow("duplicate step IDs")
        contexts.extend(mapping(s) for s in sequence(jd.get("steps")))
    for context in contexts:
        if context:
            for key, value in context.items():
                if key in ("uses", "run") and not isinstance(value, ScalarNode):
                    raise UnsupportedWorkflow(f"{key} must be a scalar")
                if key == "permissions" and not (
                    isinstance(value, MappingNode) or scalar(value) in ("read-all", "write-all")
                ):
                    raise UnsupportedWorkflow("unsupported permissions declaration")
                if key == "permissions" and isinstance(value, MappingNode) and any(
                    scalar(v) not in ("read", "write", "none") for v in mapping(value).values()
                ):
                    raise UnsupportedWorkflow("unsupported permission scope value")


def check_source(source: Source, path: str, fragment_counts: dict):
    _validate(source.root)
    root = mapping(source.root)
    findings = (_permission_finding(source, path, root.get("permissions"), "permissions", source.root)
                if source.workflow_root else [])
    events = _events(root.get("on")) if source.workflow_root else {}
    trigger = next((events[e] for e in ("pull_request_target", "workflow_run") if e in events), None)
    jobs = mapping(root.get("jobs")) if source.workflow_root else {}
    if not source.complete and not jobs:
        # Only a syntactically parsed steps fragment is eligible for local ref
        # checks. Block scalar contents are scalar nodes and never traversed as YAML.
        steps = sequence(source.root) or sequence(root.get("steps"))
        for step in steps:
            use = mapping(step).get("uses")
            target = scalar(use).split("@", 1)[0]
            occurrence = fragment_counts.get(target, 0)
            fragment_counts[target] = occurrence + 1
            findings += _action_finding(source, path, use,
                                        f"fragment/uses/{target}/{occurrence}", [], True)
        return findings, []
    limitations = []
    for job_id, job in jobs.items():
        data = mapping(job)
        prefix = f"jobs/{job_id}"
        declared = data.get("permissions")
        permission = declared if declared is not None else root.get("permissions")
        findings += _permission_finding(source, path, declared, prefix + "/permissions", job)
        job_env = data.get("env")
        workflow_env = root.get("env")
        reusable_privilege = _privilege(source, path, trigger, permission, workflow_env, job)
        if scalar(data.get("secrets")) == "inherit":
            reusable_privilege.append(_evidence(source, path, data["secrets"], "Inherited secrets."))
        findings += _action_finding(
            source, path, data.get("uses"), prefix + "/uses",
            reusable_privilege,
            not source.complete,
        )
        steps = sequence(data.get("steps"))
        checkout = None
        chains = []
        active = None
        checkout_supported = True
        for index, step in enumerate(steps):
            sd = mapping(step)
            if not sd:
                raise UnsupportedWorkflow("step must be a mapping")
            step_key = f"id/{scalar(sd['id'])}" if scalar(sd.get("id")) else f"index/{index}"
            key = f"{prefix}/steps/{step_key}"
            use = sd.get("uses")
            use_value = scalar(use)
            findings += _action_finding(
                source, path, use, key + "/uses",
                _privilege(source, path, trigger, permission, workflow_env, job_env, step),
                not source.complete,
            )
            if trigger is not None and use_value.startswith("actions/download-artifact@"):
                limitations.append("artifact provenance and execution are not resolved")
            if use_value.startswith("actions/checkout@"):
                ref = mapping(sd.get("with")).get("ref")
                checkout = ref if ref is not None and PR_HEAD.search(scalar(ref)) else None
                active = [checkout, None] if checkout is not None else None
                if active is not None:
                    chains.append(active)
                checkout_supported = not scalar(mapping(sd.get("with")).get("path"))
                if checkout is not None and not checkout_supported:
                    limitations.append("checkout path execution is not resolved")
            run = sd.get("run")
            if run is None:
                continue
            script = scalar(run)
            for match in INJECTION.finditer(script):
                if not source.changed(run):
                    continue
                # One injection finding per step, even with multiple expressions.
                privileges = _privilege(source, path, trigger, permission, workflow_env, job_env, step)
                findings.append(_finding(
                    path, "CICD-003", key + "/run", "Untrusted context is interpolated into a script",
                    f"{match[0]} is expanded directly into run script source before shell execution.",
                    "critical" if trigger is not None and _has_credentials(
                        permission, step, job_env, workflow_env)
                    else "high",
                    "Pass untrusted values through environment variables and quote them in the script.",
                    [_evidence(source, path, run, "Direct attacker-controlled context interpolation."),
                     *privileges], confidence=0.9,
                    uncertainty=[POLICY, "Shell semantics and escaping require review."], review=True,
                ))
                break
            working_dir = sd.get("working-directory") or mapping(
                mapping(data.get("defaults")).get("run")).get("working-directory") or mapping(
                mapping(root.get("defaults")).get("run")).get("working-directory")
            shell = scalar(sd.get("shell") or mapping(
                mapping(data.get("defaults")).get("run")).get("shell") or mapping(
                mapping(root.get("defaults")).get("run")).get("shell"))
            uncertain_execution = (working_dir is not None or shell not in ("", "bash", "sh")
                                   or re.search(r"(?:^|\n|&&|;)\s*cd\s", script))
            if active is not None and uncertain_execution:
                limitations.append("working directory, shell or directory changes prevent execution correlation")
            if (active is not None and checkout_supported
                    and not uncertain_execution and EXECUTION.search(script)
                    and (active[1] is None or _has_credentials(permission, workflow_env, job_env, step))):
                active[1] = (run, step)
        if trigger is not None and chains:
            executed = [c for c in chains if c[1]]
            exposed = [c for c in executed if _has_credentials(
                permission, workflow_env, job_env, c[1][1])]
            checkout, execution = (exposed or executed or chains)[0]
            evidence = [_evidence(source, path, trigger, "Privileged workflow event."),
                        _evidence(source, path, checkout, "Checkout explicitly requests PR/run head content.")]
            severity = "medium"
            if execution:
                run, step = execution
                evidence.append(_evidence(source, path, run, "Subsequent command executes checked-out content."))
                exposure = _privilege(source, path, None, permission, workflow_env, job_env, step)
                evidence += exposure
                severity = "critical" if exposure else "high"
            findings.append(_finding(
                path, "CICD-003", prefix, "Privileged workflow consumes untrusted head code",
                f"{prefix} checks out PR/run head content under a privileged event"
                + (" and subsequently executes it." if execution else "; execution is not established."),
                severity,
                "Build untrusted code with pull_request and isolate privileged metadata operations.",
                evidence, confidence=0.9 if execution else 0.75,
                uncertainty=[POLICY, "Conditions, custom actions and shell data flow are not evaluated."]
                + (["workflow_run head trust requires upstream workflow review."] if "workflow_run" in events else []),
                review=True,
            ))
    return findings, limitations
