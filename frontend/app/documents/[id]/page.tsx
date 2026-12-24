"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { DiagramSpecData, DiagramViewer } from "@/components/diagram-viewer";
import { DocumentSectionItem, SectionEditor } from "@/components/section-editor";
import { UiIcon } from "@/components/ui-icons";
import { apiFetch, formatRelativeDate } from "@/lib/api";

interface EvidenceRef {
  source_id?: string;
  block_id?: string;
  locator?: string | null;
  excerpt?: string;
}

interface RichSectionItem extends DocumentSectionItem {
  evidence_refs?: EvidenceRef[];
  blocks?: Record<string, unknown>[];
}

interface DocumentSectionsPayload {
  document_id: string;
  plan_id: string;
  version: number;
  title: string;
  document_type: string;
  items: RichSectionItem[];
}

interface DocumentVersionSummary {
  document_id: string;
  plan_id: string;
  version: number;
  title: string;
  status: string;
  provider?: string | null;
  created_at: string;
}

interface CompareDiffItem {
  section_id: string;
  title: string;
  status: string;
  old_text: string;
  new_text: string;
}

interface ComparePayload {
  changed_sections: number;
  unchanged_sections: number;
  sections: CompareDiffItem[];
}

interface ExportJobStatus {
  job_id: string;
  format: "md" | "docx" | "pdf";
  status: string;
  progress_percent: number;
  download_url?: string | null;
  error_message?: string | null;
}

interface RegenJobStatus {
  job_id: string;
  section_id: string;
  section_title: string;
  previous_document_id: string;
  status: string;
  progress_percent: number;
  error_message?: string | null;
}

type ContextTab = "evidence" | "versions" | "compare";

function DocumentWorkspaceInner() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const projectId = searchParams.get("projectId") ?? "";

  const [docId, setDocId] = useState(params.id);
  const [doc, setDoc] = useState<DocumentSectionsPayload | null>(null);
  const [versions, setVersions] = useState<DocumentVersionSummary[]>([]);
  const [selectedSectionId, setSelectedSectionId] = useState<string>("");
  const [rightOpen, setRightOpen] = useState(true);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [contextTab, setContextTab] = useState<ContextTab>("evidence");
  const [compareTargetId, setCompareTargetId] = useState<string>("");
  const [compareResult, setCompareResult] = useState<ComparePayload | null>(null);
  const [exportJob, setExportJob] = useState<ExportJobStatus | null>(null);
  const [regenJob, setRegenJob] = useState<RegenJobStatus | null>(null);
  const [rollbackBusy, setRollbackBusy] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(projectId && docId));
  const [error, setError] = useState<string | null>(
    !projectId || !docId ? "Missing projectId query parameter or document ID." : null,
  );

  const loadWorkspace = useCallback(async (pid: string, did: string) => {
    if (!pid || !did) return;
    setLoading(true);
    setError(null);
    const secRes = await apiFetch<DocumentSectionsPayload>(
      `/api/v1/projects/${pid}/documents/${did}/sections`,
    );
    if (!secRes.ok) {
      if (secRes.status !== 401) {
        setError(secRes.error.message);
      }
      setLoading(false);
      return;
    }
    setDoc(secRes.data);
    setSelectedSectionId((curr) =>
      curr && secRes.data.items.some((i) => i.section_id === curr)
        ? curr
        : secRes.data.items[0]?.section_id ?? "",
    );

    const verRes = await apiFetch<{ items: DocumentVersionSummary[] }>(
      `/api/v1/projects/${pid}/documents?plan_id=${secRes.data.plan_id}&limit=50`,
    );
    if (verRes.ok) {
      const sorted = [...(verRes.data.items ?? [])].sort((a, b) => b.version - a.version);
      setVersions(sorted);
      const other = sorted.find((v) => v.document_id !== secRes.data.document_id);
      if (other) setCompareTargetId((curr) => curr || other.document_id);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    if (!projectId || !docId) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (!cancelled) void loadWorkspace(projectId, docId);
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [docId, loadWorkspace, projectId]);

  const activeSection = useMemo(
    () => doc?.items.find((s) => s.section_id === selectedSectionId) ?? doc?.items[0] ?? null,
    [doc, selectedSectionId],
  );

  // Poll background export job while queued/running
  useEffect(() => {
    if (!exportJob || (exportJob.status !== "queued" && exportJob.status !== "running")) return;
    const timer = window.setInterval(() => {
      void apiFetch<{
        job_id: string;
        status: string;
        progress_percent: number;
        result?: { download_url?: string } | null;
        error_message?: string | null;
      }>(`/api/v1/projects/${projectId}/jobs/${exportJob.job_id}`).then((res) => {
        if (!res.ok) return;
        setExportJob((prev) =>
          prev
            ? {
                ...prev,
                status: res.data.status,
                progress_percent: res.data.progress_percent,
                download_url: res.data.result?.download_url ?? prev.download_url,
                error_message: res.data.error_message,
              }
            : null,
        );
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [exportJob, projectId]);

  const startExportJob = async (fmt: "md" | "docx" | "pdf") => {
    if (!doc) return;
    setError(null);
    const res = await apiFetch<{
      job_id: string;
      status: string;
      progress_percent: number;
      result?: { download_url?: string } | null;
    }>(`/api/v1/projects/${projectId}/jobs`, {
      method: "POST",
      body: JSON.stringify({
        job_type: "export_document",
        payload: { document_id: doc.document_id, format: fmt },
      }),
    });
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setExportJob({
      job_id: res.data.job_id,
      format: fmt,
      status: res.data.status,
      progress_percent: res.data.progress_percent,
      download_url: res.data.result?.download_url ?? null,
    });
  };

  // Poll section regeneration job while queued/running
  useEffect(() => {
    if (!regenJob || (regenJob.status !== "queued" && regenJob.status !== "running")) return;
    const timer = window.setInterval(() => {
      void apiFetch<{
        job_id: string;
        status: string;
        progress_percent: number;
        result?: { document_id?: string; document_version?: number } | null;
        error_message?: string | null;
      }>(`/api/v1/projects/${projectId}/jobs/${regenJob.job_id}`).then((res) => {
        if (!res.ok) return;
        const nextDocId = res.data.result?.document_id;
        setRegenJob((prev) =>
          prev
            ? {
                ...prev,
                status: res.data.status,
                progress_percent: res.data.progress_percent,
                error_message: res.data.error_message,
              }
            : null,
        );
        if (res.data.status === "completed" && nextDocId) {
          setCompareTargetId(regenJob.previous_document_id);
          setSavedNotice(
            `Regenerated "${regenJob.section_title}" as immutable version v${res.data.result?.document_version ?? ""}.`,
          );
          setDocId(nextDocId);
          void loadWorkspace(projectId, nextDocId);
        }
      });
    }, 1500);
    return () => window.clearInterval(timer);
  }, [loadWorkspace, projectId, regenJob]);

  const handleRegenerateSection = async () => {
    if (!doc || !activeSection) return;
    if (regenJob && (regenJob.status === "queued" || regenJob.status === "running")) return;
    const isProtected =
      activeSection.content_origin === "user_edited" ||
      activeSection.content_origin === "accepted_proposal";
    const msg = isProtected
      ? `"${activeSection.title}" is marked as ${activeSection.content_origin.replace(/_/g, " ")}. DocuMind preserves protected sections by default. Start regeneration job anyway?`
      : `Regenerate "${activeSection.title}"? Unrelated, user-edited, and accepted-proposal sections will be preserved in a new immutable version.`;
    if (!window.confirm(msg)) return;
    setError(null);
    const res = await apiFetch<{ job_id: string; status: string; progress_percent: number }>(
      `/api/v1/projects/${projectId}/jobs`,
      {
        method: "POST",
        body: JSON.stringify({
          job_type: "generate_document",
          payload: {
            plan_id: doc.plan_id,
            target_section_ids: [activeSection.section_id],
            retrieval_mode: "auto",
          },
        }),
      },
    );
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setRegenJob({
      job_id: res.data.job_id,
      section_id: activeSection.section_id,
      section_title: activeSection.title,
      previous_document_id: doc.document_id,
      status: res.data.status,
      progress_percent: res.data.progress_percent,
    });
  };

  const handleCompare = async () => {
    if (!doc || !compareTargetId) return;
    const res = await apiFetch<ComparePayload>(
      `/api/v1/projects/${projectId}/documents/compare?from_document_id=${compareTargetId}&to_document_id=${doc.document_id}`,
    );
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setCompareResult(res.data);
  };

  const handleRollback = async (targetDocId: string) => {
    setRollbackBusy(true);
    setError(null);
    const res = await apiFetch<{ document_id: string; version: number }>(
      `/api/v1/projects/${projectId}/documents/${targetDocId}/rollback`,
      { method: "POST" },
    );
    setRollbackBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setDocId(res.data.document_id);
  };

  const originDot = (origin: string) =>
    origin === "user_edited"
      ? "bg-[var(--accent)]"
      : origin === "accepted_proposal"
        ? "bg-[var(--warn)]"
        : "bg-[#9AA19B]";

  return (
    <AppShell
      title={doc?.title ?? "Document workspace"}
      fullWidth
      breadcrumbs={[
        { label: "Projects", href: "/projects" },
        ...(projectId ? [{ label: "Workspace", href: `/projects/${projectId}` }] : []),
        { label: doc ? `v${doc.version}` : "Document" },
      ]}
      headerActions={
        doc && (
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setOutlineOpen((o) => !o)}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--line)] bg-[var(--white)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink)] lg:hidden"
            >
              Outline
            </button>
            {(["md", "docx", "pdf"] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() => void startExportJob(fmt)}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--line)] bg-[var(--white)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
              >
                <UiIcon name="download" size={13} />
                {fmt.toUpperCase()}
              </button>
            ))}
            <button
              type="button"
              onClick={() => setRightOpen((o) => !o)}
              aria-pressed={rightOpen}
              aria-label="Toggle evidence panel"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--line)] bg-[var(--white)] text-[var(--ink-muted)] hover:bg-[var(--paper-warm)] hover:text-[var(--ink)]"
            >
              <UiIcon name="panel-right" size={15} />
            </button>
          </div>
        )
      }
    >
      {/* Background export job status banner */}
      {exportJob && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--line)] bg-[var(--accent-pale)] px-4 py-2 text-xs text-[var(--ink)] sm:px-6"
        >
          <span className="font-medium">
            {exportJob.status === "completed"
              ? `${exportJob.format.toUpperCase()} export ready.`
              : exportJob.status === "failed"
                ? `${exportJob.format.toUpperCase()} export failed: ${exportJob.error_message || "unknown error"}`
                : `Preparing ${exportJob.format.toUpperCase()} export (${exportJob.progress_percent}%)…`}
          </span>
          <div className="flex items-center gap-2">
            {exportJob.status === "completed" && exportJob.download_url && (
              <a
                href={exportJob.download_url}
                className="rounded-md bg-[var(--accent)] px-2.5 py-1 font-semibold text-white hover:bg-[var(--accent-hover)]"
              >
                Download {exportJob.format.toUpperCase()}
              </a>
            )}
            <button
              type="button"
              onClick={() => setExportJob(null)}
              className="text-[var(--ink-muted)] hover:text-[var(--ink)]"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="m-4 rounded-lg border border-[#E7C7C2] bg-[var(--danger-bg)] px-4 py-3 text-sm text-[var(--danger)]"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="p-8 text-sm text-[var(--ink-muted)]">Loading document workspace…</div>
      ) : !doc ? (
        <div className="p-8">
          <p className="text-sm text-[var(--ink-muted)]">Unable to open this document.</p>
          <Link href="/projects" className="mt-3 inline-block text-sm font-semibold text-[var(--accent)]">
            Return to projects
          </Link>
        </div>
      ) : (
        <div className="grid min-h-[calc(100vh-3.5rem)] grid-cols-1 lg:grid-cols-[240px_1fr_auto]">
          {/* Left panel: Document structure */}
          <aside
            aria-label="Document outline"
            className={`border-b border-[var(--line)] bg-[var(--white)] p-4 lg:border-r lg:border-b-0 ${
              outlineOpen ? "block" : "hidden lg:block"
            }`}
          >
            <p className="font-mono-tech mb-1 truncate text-[11px] font-medium text-[var(--ink-soft)]" title={`v${doc.version} · ${doc.document_type}`}>
              v{doc.version} · {doc.document_type.replace(/_/g, " ")}
            </p>
            <h2 className="mb-3 text-sm font-semibold text-[var(--ink)]">Document outline</h2>
            <ul className="space-y-1">
              {doc.items.map((sec, idx) => {
                const active = activeSection?.section_id === sec.section_id;
                return (
                  <li key={sec.section_id}>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedSectionId(sec.section_id);
                        setOutlineOpen(false);
                      }}
                      className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition ${
                        active
                          ? "bg-[var(--accent-pale)] font-semibold text-[var(--accent)]"
                          : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)] hover:text-[var(--ink)]"
                      }`}
                    >
                      <span className="font-mono-tech text-[10px] text-[var(--ink-soft)]">
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      <span className="min-w-0 flex-1 truncate">{sec.title}</span>
                      <span
                        title={sec.content_origin}
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${originDot(sec.content_origin)}`}
                      />
                    </button>
                  </li>
                );
              })}
            </ul>
          </aside>

          {/* Center panel: Reader / Editor */}
          <div className="min-w-0 bg-[var(--paper)] px-4 py-6 sm:px-8 sm:py-8">
            <div className="mx-auto max-w-3xl">
              <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="font-editorial text-3xl font-normal tracking-tight text-[var(--ink)]">
                    {doc.title}
                  </h2>
                  <p className="font-mono-tech mt-1 text-xs text-[var(--ink-soft)]">
                    Immutable version v{doc.version} · {doc.items.length} sections
                  </p>
                </div>
                {activeSection && (
                  <button
                    type="button"
                    disabled={Boolean(
                      regenJob && (regenJob.status === "queued" || regenJob.status === "running"),
                    )}
                    onClick={() => void handleRegenerateSection()}
                    className="rounded-lg border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)] disabled:opacity-50"
                  >
                    {regenJob && (regenJob.status === "queued" || regenJob.status === "running")
                      ? `Regenerating (${regenJob.progress_percent}%)…`
                      : "Regenerate section"}
                  </button>
                )}
              </div>

              {regenJob && (
                <div
                  role="status"
                  className={`mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border px-4 py-2 text-xs ${
                    regenJob.status === "failed"
                      ? "border-[#E7C7C2] bg-[var(--danger-bg)] text-[var(--danger)]"
                      : "border-[var(--accent-line)] bg-[var(--accent-pale)] text-[var(--accent)]"
                  }`}
                >
                  <span>
                    {regenJob.status === "completed"
                      ? `Regenerated "${regenJob.section_title}".`
                      : regenJob.status === "failed"
                        ? `Regeneration failed for "${regenJob.section_title}": ${regenJob.error_message || "unknown error"}`
                        : `Regenerating "${regenJob.section_title}" (${regenJob.progress_percent}%)…`}
                  </span>
                  <div className="flex items-center gap-2">
                    {regenJob.status === "completed" && (
                      <button
                        type="button"
                        onClick={() => {
                          setContextTab("compare");
                          setRightOpen(true);
                        }}
                        className="font-semibold underline"
                      >
                        Compare versions
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setRegenJob(null)}
                      className="text-[var(--ink-muted)] hover:text-[var(--ink)]"
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              )}

              {savedNotice && (
                <div
                  role="status"
                  className="mb-4 rounded-lg border border-[var(--accent-line)] bg-[var(--accent-pale)] px-4 py-2 text-xs font-medium text-[var(--accent)]"
                >
                  {savedNotice}
                </div>
              )}

              {activeSection &&
                activeSection.blocks &&
                activeSection.blocks.some((b) => b.block_type === "diagram_placeholder") && (
                  <div className="mt-5 space-y-3">
                    {activeSection.blocks
                      .filter((b) => b.block_type === "diagram_placeholder")
                      .map((blk, i) => (
                        <DiagramViewer
                          key={String(blk.block_id ?? i)}
                          title={String(blk.title ?? "Diagram")}
                          description={String(blk.description ?? "")}
                          diagramType={String(blk.diagram_type ?? "flowchart")}
                          spec={(blk.diagram_spec as DiagramSpecData | null | undefined) ?? null}
                          onSaveSpec={async (nextSpec) => {
                            const bid = String(blk.block_id ?? "");
                            if (!bid) return;
                            setError(null);
                            const res = await apiFetch<{
                              document_id: string;
                              version: number;
                              section: RichSectionItem;
                            }>(
                              `/api/v1/projects/${projectId}/documents/${doc.document_id}/sections/${activeSection.section_id}`,
                              {
                                method: "PATCH",
                                body: JSON.stringify({
                                  expected_version: doc.version,
                                  content: activeSection.text || " ",
                                  diagram_specs: { [bid]: nextSpec },
                                  change_summary: `Updated diagram "${nextSpec.title}"`,
                                }),
                              },
                            );
                            if (!res.ok) {
                              setError(res.error.message);
                              return;
                            }
                            setSavedNotice(
                              `Saved diagram "${nextSpec.title}" as immutable version v${res.data.version}.`,
                            );
                            setDocId(res.data.document_id);
                            void loadWorkspace(projectId, res.data.document_id);
                          }}
                        />
                      ))}
                  </div>
                )}

              {activeSection ? (
                <SectionEditor
                  key={`${doc.document_id}-${activeSection.section_id}`}
                  projectId={projectId}
                  documentId={doc.document_id}
                  documentVersion={doc.version}
                  section={activeSection}
                  onSaved={({ documentId: nextDocId, version: nextVersion, section: nextSec }) => {
                    setSavedNotice(`Saved as immutable version v${nextVersion}.`);
                    setDocId(nextDocId);
                    setDoc((prev) => {
                      if (!prev) return prev;
                      return {
                        ...prev,
                        document_id: nextDocId,
                        version: nextVersion,
                        items: prev.items.map((item) =>
                          item.section_id === nextSec.section_id ? { ...item, ...nextSec } : item,
                        ),
                      };
                    });
                    void loadWorkspace(projectId, nextDocId);
                  }}
                />
              ) : (
                <p className="text-sm text-[var(--ink-muted)]">This document has no editable sections.</p>
              )}
            </div>
          </div>

          {/* Right panel: Context & Evidence (collapsible) */}
          {rightOpen && (
            <aside
              aria-label="Context and evidence"
              className="w-full border-t border-[var(--line)] bg-[var(--white)] p-4 lg:w-[300px] lg:border-t-0 lg:border-l"
            >
              <div role="tablist" aria-label="Context tabs" className="mb-4 flex gap-1 border-b border-[var(--line-light)]">
                {(["evidence", "versions", "compare"] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    role="tab"
                    aria-selected={contextTab === t}
                    onClick={() => setContextTab(t)}
                    className={`-mb-px border-b-2 px-2.5 py-2 text-xs font-medium capitalize ${
                      contextTab === t
                        ? "border-[var(--accent)] text-[var(--accent)]"
                        : "border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>

              {contextTab === "evidence" ? (
                <div className="space-y-3">
                  <p className="text-xs font-semibold text-[var(--ink)]">
                    Citations for {activeSection?.title ?? "section"}
                  </p>
                  {activeSection?.evidence_refs && activeSection.evidence_refs.length > 0 ? (
                    activeSection.evidence_refs.map((ref, idx) => (
                      <div
                        key={`${ref.block_id ?? idx}`}
                        className="rounded-lg border border-[var(--line-light)] bg-[var(--paper)] p-3"
                      >
                        <p className="font-mono-tech text-[10px] text-[var(--accent)]">
                          {ref.locator || "Source block"}
                        </p>
                        {ref.excerpt && (
                          <p className="mt-1 text-xs leading-relaxed text-[var(--ink-muted)]">
                            {ref.excerpt}
                          </p>
                        )}
                      </div>
                    ))
                  ) : activeSection?.citation_ids && activeSection.citation_ids.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {activeSection.citation_ids.map((cid) => (
                        <code
                          key={cid}
                          className="font-mono-tech rounded border border-[var(--line)] bg-[var(--paper)] px-2 py-1 text-[11px]"
                        >
                          {cid}
                        </code>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-[var(--ink-soft)]">
                      No direct citations attached to this section.
                    </p>
                  )}
                </div>
              ) : contextTab === "versions" ? (
                <div className="space-y-2">
                  {versions.map((v) => {
                    const isCurrent = v.document_id === doc.document_id;
                    return (
                      <div
                        key={v.document_id}
                        className={`rounded-lg border p-3 ${
                          isCurrent
                            ? "border-[var(--accent-line)] bg-[var(--accent-pale)]"
                            : "border-[var(--line-light)] bg-[var(--paper)]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono-tech text-xs font-semibold text-[var(--ink)]">
                            v{v.version}
                          </span>
                          <span className="text-[10px] text-[var(--ink-soft)]">
                            {formatRelativeDate(v.created_at)}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[11px] text-[var(--ink-muted)]">
                          {v.provider || "generated"} · {v.status}
                        </p>
                        {!isCurrent && (
                          <div className="mt-2 flex gap-2">
                            <button
                              type="button"
                              onClick={() => setDocId(v.document_id)}
                              className="text-[11px] font-medium text-[var(--accent)] hover:underline"
                            >
                              View
                            </button>
                            <button
                              type="button"
                              disabled={rollbackBusy}
                              onClick={() => void handleRollback(v.document_id)}
                              className="text-[11px] font-medium text-[var(--ink-muted)] hover:text-[var(--ink)]"
                            >
                              Restore as new version
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="space-y-3">
                  <label htmlFor="compare-version" className="block text-xs font-medium text-[var(--ink)]">
                    Compare against version
                  </label>
                  <select
                    id="compare-version"
                    value={compareTargetId}
                    onChange={(e) => setCompareTargetId(e.target.value)}
                    className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-2.5 py-1.5 text-xs text-[var(--ink)]"
                  >
                    <option value="">Select a version…</option>
                    {versions
                      .filter((v) => v.document_id !== doc.document_id)
                      .map((v) => (
                        <option key={v.document_id} value={v.document_id}>
                          v{v.version} ({formatRelativeDate(v.created_at)})
                        </option>
                      ))}
                  </select>
                  <button
                    type="button"
                    disabled={!compareTargetId}
                    onClick={() => void handleCompare()}
                    className="w-full rounded-lg bg-[var(--accent)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
                  >
                    Compare versions
                  </button>
                  {compareResult && (
                    <div className="space-y-2 pt-2">
                      <p className="font-mono-tech text-[11px] text-[var(--ink-muted)]">
                        {compareResult.changed_sections} changed · {compareResult.unchanged_sections} unchanged
                      </p>
                      {(compareResult.sections ?? [])
                        .filter((d) => d.status !== "unchanged")
                        .map((diff) => (
                          <div
                            key={diff.section_id}
                            className="rounded-lg border border-[var(--line-light)] bg-[var(--paper)] p-2.5 text-xs"
                          >
                            <p className="font-semibold text-[var(--ink)]">{diff.title}</p>
                            <p className="font-mono-tech text-[10px] text-[var(--accent)]">
                              {diff.status}
                            </p>
                          </div>
                        ))}
                    </div>
                  )}
                </div>
              )}
            </aside>
          )}
        </div>
      )}
    </AppShell>
  );
}

export default function DocumentEditorPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[var(--paper)]" />}>
      <DocumentWorkspaceInner />
    </Suspense>
  );
}
