"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { apiFetch, ProjectSummary } from "@/lib/api";

interface FindingRecord {
  finding_id: string;
  category: string;
  severity: string;
  status: string;
  explanation: string;
  suggested_resolution?: string;
  affected_sections?: string[];
  claims?: string[];
}

interface ProposalRecord {
  proposal_id: string;
  section_id: string;
  section_title: string;
  status: string;
  reason: string;
  what_changed: string;
  original_origin: string;
  base_document_version: number;
}

function IntelligenceInner() {
  const searchParams = useSearchParams();
  const initialProjectId = searchParams.get("projectId") ?? "";

  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectId, setProjectId] = useState(initialProjectId);
  const [findings, setFindings] = useState<FindingRecord[]>([]);
  const [proposals, setProposals] = useState<ProposalRecord[]>([]);
  const [selectedFinding, setSelectedFinding] = useState<FindingRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void apiFetch<{ items: ProjectSummary[] }>("/api/v1/projects").then((res) => {
      if (res.ok) {
        setProjects(res.data.items);
        if (!initialProjectId && res.data.items.length > 0) {
          setProjectId(res.data.items[0].project_id);
        }
      }
    });
  }, [initialProjectId]);

  const loadIntelligence = useCallback(async (pid: string) => {
    if (!pid) return;
    setError(null);
    const [fRes, pRes] = await Promise.all([
      apiFetch<FindingRecord[]>(`/api/v1/projects/${pid}/consistency/findings`),
      apiFetch<ProposalRecord[]>(`/api/v1/projects/${pid}/proposals`),
    ]);
    if (fRes.ok && Array.isArray(fRes.data)) {
      setFindings(fRes.data);
      setSelectedFinding((curr) =>
        curr && fRes.data.some((f) => f.finding_id === curr.finding_id)
          ? curr
          : fRes.data[0] ?? null,
      );
    }
    if (pRes.ok && Array.isArray(pRes.data)) {
      setProposals(pRes.data);
    }
  }, []);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (!cancelled) void loadIntelligence(projectId);
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [loadIntelligence, projectId]);

  const runAnalysis = async () => {
    if (!projectId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    const res = await apiFetch<FindingRecord[]>(
      `/api/v1/projects/${projectId}/consistency/analyze`,
      { method: "POST" },
    );
    setBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setNotice(`Consistency analysis completed (${res.data.length} findings).`);
    await loadIntelligence(projectId);
  };

  const decideProposal = async (proposalId: string, decision: "approve" | "reject") => {
    if (!projectId) return;
    setError(null);
    const res = await apiFetch<ProposalRecord>(
      `/api/v1/projects/${projectId}/proposals/${proposalId}/${decision}`,
      {
        method: "POST",
        body: JSON.stringify({ note: `${decision}d via intelligence review` }),
      },
    );
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setNotice(`Proposal ${decision}d.`);
    await loadIntelligence(projectId);
  };

  return (
    <AppShell
      title="Intelligence"
      headerActions={
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select project"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="rounded-lg border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs font-medium text-[var(--ink)]"
          >
            {projects.length === 0 && <option value="">No projects</option>}
            {projects.map((p) => (
              <option key={p.project_id} value={p.project_id}>
                {p.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={!projectId || busy}
            onClick={() => void runAnalysis()}
            className="rounded-lg bg-[var(--accent)] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
          >
            {busy ? "Analyzing…" : "Run analysis"}
          </button>
        </div>
      }
    >
      {notice && (
        <div role="status" className="mb-4 rounded-lg border border-[var(--accent-line)] bg-[var(--accent-pale)] px-4 py-2.5 text-sm text-[var(--accent)]">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="mb-4 rounded-lg border border-[#E7C7C2] bg-[var(--danger-bg)] px-4 py-2.5 text-sm text-[var(--danger)]">
          {error}
        </div>
      )}

      {!projectId ? (
        <div className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-8 text-center text-sm text-[var(--ink-muted)]">
          Create a project first to run cross-document consistency analysis and review update proposals.
        </div>
      ) : (
        <div className="space-y-8">
          <section className="grid grid-cols-1 gap-5 lg:grid-cols-[1.1fr_1fr]">
            <div className="rounded-xl border border-[var(--line)] bg-[var(--white)]">
              <div className="border-b border-[var(--line-light)] px-4 py-3">
                <h2 className="text-sm font-semibold text-[var(--ink)]">
                  Consistency findings ({findings.length})
                </h2>
              </div>
              {findings.length === 0 ? (
                <p className="p-5 text-sm text-[var(--ink-muted)]">
                  No findings recorded yet. Run consistency analysis to scan project documents and sources.
                </p>
              ) : (
                <div className="divide-y divide-[var(--line-light)]">
                  {findings.map((f) => {
                    const active = selectedFinding?.finding_id === f.finding_id;
                    return (
                      <button
                        key={f.finding_id}
                        type="button"
                        onClick={() => setSelectedFinding(f)}
                        className={`block w-full px-4 py-3 text-left transition ${
                          active ? "bg-[var(--accent-pale)]" : "hover:bg-[var(--paper)]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold capitalize text-[var(--ink)]">
                            {f.category.replace(/_/g, " ")}
                          </span>
                          <span className="font-mono-tech text-[10px] font-medium text-[var(--warn)]">
                            {f.severity}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-2 text-xs text-[var(--ink-muted)]">
                          {f.explanation}
                        </p>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-5">
              <h2 className="text-sm font-semibold text-[var(--ink)]">Finding detail</h2>
              {selectedFinding ? (
                <div className="mt-3 space-y-3 text-sm">
                  <div className="flex flex-wrap gap-2">
                    <span className="rounded-full border border-[#E9D4B5] bg-[var(--warn-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--warn)]">
                      {selectedFinding.severity}
                    </span>
                    <span className="rounded-full border border-[var(--line)] bg-[var(--paper-warm)] px-2.5 py-0.5 text-xs font-medium text-[var(--ink-muted)]">
                      {selectedFinding.status}
                    </span>
                  </div>
                  <p className="text-sm leading-relaxed text-[var(--ink)]">
                    {selectedFinding.explanation}
                  </p>
                  {selectedFinding.suggested_resolution && (
                    <div className="rounded-lg border border-[var(--line-light)] bg-[var(--paper)] p-3 text-xs text-[var(--ink-muted)]">
                      <strong className="text-[var(--ink)]">Suggested resolution:</strong>{" "}
                      {selectedFinding.suggested_resolution}
                    </div>
                  )}
                  {selectedFinding.affected_sections && selectedFinding.affected_sections.length > 0 && (
                    <div>
                      <p className="text-xs font-semibold text-[var(--ink-soft)]">Affected sections</p>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {selectedFinding.affected_sections.map((sec) => (
                          <code
                            key={sec}
                            className="font-mono-tech rounded border border-[var(--line)] bg-[var(--paper)] px-2 py-0.5 text-[11px]"
                          >
                            {sec}
                          </code>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <p className="mt-3 text-xs text-[var(--ink-soft)]">
                  Select a finding to inspect its explanation and affected sections.
                </p>
              )}
            </div>
          </section>

          <section className="rounded-xl border border-[var(--line)] bg-[var(--white)]">
            <div className="border-b border-[var(--line-light)] px-4 py-3">
              <h2 className="text-sm font-semibold text-[var(--ink)]">
                Proposed section updates ({proposals.length})
              </h2>
            </div>
            {proposals.length === 0 ? (
              <p className="p-5 text-sm text-[var(--ink-muted)]">
                No selective update proposals pending review.
              </p>
            ) : (
              <div className="divide-y divide-[var(--line-light)]">
                {proposals.map((p) => (
                  <div key={p.proposal_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5">
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-[var(--ink)]">{p.section_title}</p>
                      <p className="text-xs text-[var(--ink-muted)]">{p.what_changed || p.reason}</p>
                      <p className="font-mono-tech mt-0.5 text-[10px] text-[var(--ink-soft)]">
                        Base v{p.base_document_version} · {p.status}
                      </p>
                    </div>
                    {p.status === "pending" && (
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => void decideProposal(p.proposal_id, "reject")}
                          className="rounded-md border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs font-medium text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
                        >
                          Reject
                        </button>
                        <button
                          type="button"
                          onClick={() => void decideProposal(p.proposal_id, "approve")}
                          className="rounded-md bg-[var(--accent)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)]"
                        >
                          Approve
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </AppShell>
  );
}

export default function IntelligencePage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[var(--paper)]" />}>
      <IntelligenceInner />
    </Suspense>
  );
}
