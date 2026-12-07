"use client";

import { useState } from "react";

import { FindingsList } from "@/components/findings";
import type { ReviewReport } from "@/types/findings";
import { STATUS_AFTER_ACTION, type ReviewDecision, type ReviewDecisionDraft } from "@/types/review";

const report: ReviewReport = {
  pr_number: 202,
  repo_url: "https://github.com/example/sample-project",
  commit_sha: "202eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
  generated_at: "2026-11-18T15:02:00Z",
  agents_run: ["cicd", "release"],
  agents_failed: [],
  agents_partial: ["release"],
  requires_human_review: true,
  findings: [
    {
      id: "demo-1",
      agent: "cicd",
      check_id: "CICD-001",
      subject: { file_path: ".github/workflows/lint.yml", key: "permissions" },
      title: "Workflow grants write access to a read-only job",
      description: "The lint job checks out source files and reports lint results.",
      severity: "high",
      recommendation: "Restrict the workflow token to contents: read.",
      evidence: [
        {
          file_path: ".github/workflows/lint.yml",
          line_start: 7,
          line_end: 8,
          observation: "The workflow grants write access to repository contents.",
        },
      ],
      confidence: 0.95,
      uncertainty: ["Repository-level token restrictions were unavailable."],
      requires_human_review: true,
    },
    {
      id: "demo-2",
      agent: "release",
      check_id: "REL-001",
      subject: { file_path: "package.json", key: "files" },
      title: "Release artifact includes source maps",
      description: "The package includes source maps beside the bundled JavaScript.",
      severity: "medium",
      recommendation: "Exclude source maps from the public artifact if the release policy requires it.",
      evidence: [
        {
          file_path: "package.json",
          line_start: 12,
          line_end: null,
          observation: "The published file list includes the entire build output directory.",
        },
      ],
      confidence: 0.7,
      uncertainty: ["The repository's source map publication policy was unavailable."],
      requires_human_review: false,
    },
  ],
};

export default function FindingsDemoPage() {
  const [history, setHistory] = useState<Record<string, ReviewDecision[]>>({});

  const statuses = Object.fromEntries(
    Object.entries(history).map(([key, decisions]) => [key, STATUS_AFTER_ACTION[decisions[0].action]]),
  );

  function recordDecision(draft: ReviewDecisionDraft) {
    const decision: ReviewDecision = {
      ...draft,
      commit_sha: report.commit_sha,
      reviewer: "demo-reviewer",
      decided_at: new Date().toISOString(),
    };

    setHistory((current) => ({
      ...current,
      [draft.finding_key]: [decision, ...(current[draft.finding_key] ?? [])],
    }));
  }

  return (
    <main className="py-6">
      <header className="mx-auto max-w-4xl px-4">
        <h1 className="text-2xl font-semibold">Sentinel findings demo</h1>
        <p className="mt-1 text-sm text-slate-600">
          Sample report. Review decisions reset when you reload the page.
        </p>
      </header>
      <FindingsList report={report} statuses={statuses} history={history} onDecision={recordDecision} />
    </main>
  );
}
