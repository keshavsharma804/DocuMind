"use client";

import { useState } from "react";

type TabId = "traceability" | "consistency" | "impact" | "proposals" | "evaluation";

type EvalScenario = {
  scenario_id: string;
  title: string;
  passed: boolean;
  human_reviewed: boolean;
  latency_ms: number;
  notes: string[];
};

type Finding = {
  finding_id: string;
  category: string;
  severity: string;
  explanation: string;
  status: string;
  affected_sections: string[];
  claims: string[];
};

type TraceabilityReport = {
  total_requirements: number;
  covered_requirements: number;
  uncovered_requirements: string[];
  missing_design: string[];
  missing_tests: string[];
  orphaned_components: string[];
  rows: Array<{
    requirement_id: string;
    requirement_name: string;
    documentation_covered: boolean;
    implementation_status: string;
    gaps: string[];
  }>;
};

type ImpactReport = {
  report_id: string;
  overall_impact: string;
  summary: string;
  affected_sections: string[];
  unaffected_sections: string[];
  ordered_update_plan: string[];
};

type Proposal = {
  proposal_id: string;
  document_id: string;
  section_id: string;
  section_title: string;
  status: string;
  reason: string;
  what_changed: string;
  original_content: string;
  proposed_content: string;
  manual_edit_preserved: boolean;
  resulting_document_version: number | null;
};

export function IntelligenceWorkspace() {
  const [projectId, setProjectId] = useState("00000000-0000-0000-0000-000000000001");
  const [tab, setTab] = useState<TabId>("evaluation");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [scenarios, setScenarios] = useState<EvalScenario[]>([]);
  const [traceability, setTraceability] = useState<TraceabilityReport | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [impacts, setImpacts] = useState<ImpactReport[]>([]);
  const [proposals, setProposals] = useState<Proposal[]>([]);

  async function callApi(path: string, init?: RequestInit) {
    setLoading(true);
    setMessage(null);
    try {
      const resp = await fetch(`/api/intelligence/${path}`, {
        headers: { "Content-Type": "application/json" },
        ...init,
      });
      const data = await resp.json();
      if (!resp.ok) {
        setMessage(data?.error?.message || `Request failed (${resp.status}).`);
        return null;
      }
      return data;
    } catch {
      setMessage("Unable to reach backend intelligence API.");
      return null;
    } finally {
      setLoading(false);
    }
  }

  async function loadAll() {
    const [tr, f, imp, prop] = await Promise.all([
      callApi(`projects/${projectId}/traceability`),
      callApi(`projects/${projectId}/consistency/findings`),
      callApi(`projects/${projectId}/impact/reports`),
      callApi(`projects/${projectId}/proposals`),
    ]);
    if (tr) setTraceability(tr);
    if (Array.isArray(f)) setFindings(f);
    if (Array.isArray(imp)) setImpacts(imp);
    if (Array.isArray(prop)) setProposals(prop);
  }

  async function runEvaluation() {
    const data = await callApi(`projects/${projectId}/intelligence/evaluation`);
    if (data?.scenarios) {
      setScenarios(data.scenarios);
      setMessage(
        `Evaluation complete: ${data.passed_scenarios}/${data.total_scenarios} scenarios passed (${data.human_reviewed_scenarios} human-reviewed).`,
      );
    }
  }

  async function decideProposal(proposalId: string, action: "approve" | "reject") {
    const data = await callApi(`projects/${projectId}/proposals/${proposalId}/${action}`, {
      method: "POST",
      body: JSON.stringify({ note: `${action}d via intelligence workspace` }),
    });
    if (data) {
      setMessage(`Proposal ${action}d.`);
      const prop = await callApi(`projects/${projectId}/proposals`);
      if (Array.isArray(prop)) setProposals(prop);
    }
  }

  async function resolveFinding(findingId: string, status: "acknowledged" | "resolved") {
    const data = await callApi(`projects/${projectId}/consistency/findings/${findingId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    if (data) {
      const f = await callApi(`projects/${projectId}/consistency/findings`);
      if (Array.isArray(f)) setFindings(f);
    }
  }

  return (
    <div style={{ maxWidth: 1120, margin: "0 auto", padding: "32px 24px 64px" }}>
      <header style={{ display: "flex", flexWrap: "wrap", gap: 16, alignItems: "center", justifyContent: "space-between", marginBottom: 24 }}>
        <div>
          <p style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.08em", opacity: 0.7, marginBottom: 6 }}>
            Phase 6 · Document Intelligence
          </p>
          <h1 style={{ fontSize: 28, fontWeight: 700, margin: 0 }}>Consistency &amp; Change Impact</h1>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <input
            aria-label="Project ID"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid #d4d3cd", minWidth: 290, fontSize: 13 }}
          />
          <button
            type="button"
            onClick={loadAll}
            disabled={loading}
            style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid #2f6248", background: "#2f6248", color: "#fff", cursor: "pointer", fontSize: 13 }}
          >
            Load project
          </button>
          <button
            type="button"
            onClick={runEvaluation}
            disabled={loading}
            style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid #c9c8c2", background: "#fff", cursor: "pointer", fontSize: 13 }}
          >
            Run 10-scenario eval
          </button>
        </div>
      </header>

      {message && (
        <div role="status" style={{ padding: "10px 14px", borderRadius: 8, background: "#edf4f0", border: "1px solid #bfd5c8", marginBottom: 20, fontSize: 13 }}>
          {message}
        </div>
      )}

      <nav aria-label="Intelligence views" style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 24, borderBottom: "1px solid #e4e3dd", paddingBottom: 12 }}>
        {(
          [
            ["evaluation", "Evaluation (10 scenarios)"],
            ["traceability", "Traceability"],
            ["consistency", `Findings (${findings.length})`],
            ["impact", `Impact Reports (${impacts.length})`],
            ["proposals", `Proposals (${proposals.length})`],
          ] as Array<[TabId, string]>
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            style={{
              padding: "8px 14px",
              borderRadius: 999,
              border: "1px solid " + (tab === id ? "#2f6248" : "#d9d8d2"),
              background: tab === id ? "#2f6248" : "#fff",
              color: tab === id ? "#fff" : "#1f211d",
              cursor: "pointer",
              fontSize: 13,
              fontWeight: 600,
            }}
          >
            {label}
          </button>
        ))}
      </nav>

      {tab === "evaluation" && (
        <section>
          {scenarios.length === 0 ? (
            <p style={{ opacity: 0.75, fontSize: 14 }}>Click &ldquo;Run 10-scenario eval&rdquo; to execute the deterministic Phase 6 suite.</p>
          ) : (
            <div style={{ display: "grid", gap: 10 }}>
              {scenarios.map((s) => (
                <article key={s.scenario_id} style={{ padding: 14, borderRadius: 10, border: "1px solid #e2e1db", background: "#fff" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center" }}>
                    <strong>{s.title}</strong>
                    <span style={{ fontSize: 12, padding: "2px 8px", borderRadius: 999, background: s.passed ? "#e6f2eb" : "#fbeaea", color: s.passed ? "#23533a" : "#8f2424" }}>
                      {s.passed ? "PASS" : "FAIL"}
                    </span>
                  </div>
                  <p style={{ margin: "6px 0 0", fontSize: 12, opacity: 0.75 }}>
                    {s.scenario_id} · {s.latency_ms} ms · human-reviewed: {s.human_reviewed ? "yes" : "no"} · {s.notes.join(" | ")}
                  </p>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === "traceability" && (
        <section>
          {!traceability ? (
            <p style={{ opacity: 0.75, fontSize: 14 }}>Load a project to inspect requirement traceability.</p>
          ) : (
            <div style={{ display: "grid", gap: 14 }}>
              <p style={{ fontSize: 14 }}>
                Requirements covered: <strong>{traceability.covered_requirements}/{traceability.total_requirements}</strong> · Uncovered: {traceability.uncovered_requirements.length} · Orphaned components: {traceability.orphaned_components.length}
              </p>
              {traceability.rows.map((r) => (
                <article key={r.requirement_id} style={{ padding: 14, borderRadius: 10, border: "1px solid #e2e1db", background: "#fff" }}>
                  <strong>{r.requirement_name}</strong>
                  <p style={{ margin: "6px 0 0", fontSize: 12, opacity: 0.78 }}>
                    Documentation: {r.documentation_covered ? "covered" : "uncovered"} · Implementation: {r.implementation_status} · Gaps: {r.gaps.length ? r.gaps.join(", ") : "none"}
                  </p>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {tab === "consistency" && (
        <section style={{ display: "grid", gap: 12 }}>
          {findings.length === 0 ? (
            <p style={{ opacity: 0.75, fontSize: 14 }}>No consistency findings loaded for this project.</p>
          ) : (
            findings.map((f) => (
              <article key={f.finding_id} style={{ padding: 14, borderRadius: 10, border: "1px solid #e2e1db", background: "#fff" }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                  <strong>[{f.severity.toUpperCase()}] {f.category}</strong>
                  <span style={{ fontSize: 12, opacity: 0.75 }}>{f.status}</span>
                </div>
                <p style={{ margin: "8px 0", fontSize: 14 }}>{f.explanation}</p>
                <div style={{ display: "flex", gap: 8 }}>
                  <button type="button" onClick={() => resolveFinding(f.finding_id, "acknowledged")} style={{ padding: "5px 10px", borderRadius: 6, border: "1px solid #ccc", background: "#fff", cursor: "pointer", fontSize: 12 }}>Acknowledge</button>
                  <button type="button" onClick={() => resolveFinding(f.finding_id, "resolved")} style={{ padding: "5px 10px", borderRadius: 6, border: "1px solid #2f6248", background: "#2f6248", color: "#fff", cursor: "pointer", fontSize: 12 }}>Mark resolved</button>
                </div>
              </article>
            ))
          )}
        </section>
      )}

      {tab === "impact" && (
        <section style={{ display: "grid", gap: 12 }}>
          {impacts.length === 0 ? (
            <p style={{ opacity: 0.75, fontSize: 14 }}>No impact reports loaded for this project.</p>
          ) : (
            impacts.map((imp) => (
              <article key={imp.report_id} style={{ padding: 14, borderRadius: 10, border: "1px solid #e2e1db", background: "#fff" }}>
                <strong>Impact: {imp.overall_impact}</strong>
                <p style={{ margin: "6px 0", fontSize: 14 }}>{imp.summary}</p>
                <p style={{ margin: 0, fontSize: 12, opacity: 0.78 }}>
                  Affected sections: {imp.affected_sections.join(", ") || "none"} · Preserved: {imp.unaffected_sections.join(", ") || "none"}
                </p>
              </article>
            ))
          )}
        </section>
      )}

      {tab === "proposals" && (
        <section style={{ display: "grid", gap: 12 }}>
          {proposals.length === 0 ? (
            <p style={{ opacity: 0.75, fontSize: 14 }}>No update proposals loaded for this project.</p>
          ) : (
            proposals.map((p) => (
              <article key={p.proposal_id} style={{ padding: 14, borderRadius: 10, border: "1px solid #e2e1db", background: "#fff" }}>
                <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                  <strong>{p.section_title} ({p.section_id})</strong>
                  <span style={{ fontSize: 12, opacity: 0.75 }}>{p.status}{p.resulting_document_version ? ` → v${p.resulting_document_version}` : ""}</span>
                </div>
                <p style={{ margin: "6px 0", fontSize: 13 }}>{p.what_changed} — {p.reason}</p>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 10, marginTop: 8 }}>
                  <pre style={{ margin: 0, padding: 10, borderRadius: 6, background: "#f6f5f1", fontSize: 12, whiteSpace: "pre-wrap" }}>{p.original_content || "(empty)"}</pre>
                  <pre style={{ margin: 0, padding: 10, borderRadius: 6, background: "#edf4f0", fontSize: 12, whiteSpace: "pre-wrap" }}>{p.proposed_content}</pre>
                </div>
                {p.status === "pending" && (
                  <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
                    <button type="button" onClick={() => decideProposal(p.proposal_id, "approve")} style={{ padding: "6px 12px", borderRadius: 6, border: "1px solid #2f6248", background: "#2f6248", color: "#fff", cursor: "pointer", fontSize: 12 }}>Approve update</button>
                    <button type="button" onClick={() => decideProposal(p.proposal_id, "reject")} style={{ padding: "6px 12px", borderRadius: 6, border: "1px solid #c9c8c2", background: "#fff", cursor: "pointer", fontSize: 12 }}>Reject</button>
                  </div>
                )}
              </article>
            ))
          )}
        </section>
      )}
    </div>
  );
}
