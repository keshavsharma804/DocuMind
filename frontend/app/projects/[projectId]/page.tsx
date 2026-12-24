"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import {
  buildCreationSpecPayload,
  CustomizeDocumentPanel,
  DEFAULT_CUSTOMIZATION,
  DocumentCustomizationState,
} from "@/components/customize-document-panel";
import { EditablePlanSection, PlanOutlineEditor } from "@/components/plan-outline-editor";
import { UiIcon } from "@/components/ui-icons";
import {
  apiFetch,
  approvePlan,
  cancelGeneration,
  cancelJob,
  createPlan,
  createTranscriptSource,
  createWebpageSource,
  createYouTubeSource,
  deleteSource,
  formatRelativeDate,
  getGeneration,
  getGenerationErrors,
  getPlanValidation,
  listDocumentTypes,
  listDocuments,
  listJobs,
  listPlans,
  listSources,
  ProjectSummary,
  retryJob,
  SourceListResponse,
  startGeneration,
  submitJob,
  uploadSourceFile,
  type DocumentTypeSpec,
  type GeneratedDocumentSummary,
  type GenerationIssue,
  type JobResponse,
  type PlanCreateRequest,
  type PlanResponse,
} from "@/lib/api";

type WorkspaceTab = "overview" | "sources" | "documents" | "intelligence";

interface FindingItem {
  finding_id: string;
  category: string;
  severity: string;
  explanation: string;
  status: string;
}

function StatusPill({ status }: { status: string }) {
  const s = status.toLowerCase();
  const tone =
    s === "completed" || s === "extracted" || s === "ready" || s === "approved" || s === "valid"
      ? "border-[var(--accent-line)] bg-[var(--accent-pale)] text-[var(--accent)]"
      : s === "failed" || s === "critical" || s === "high"
        ? "border-[#E7C7C2] bg-[var(--danger-bg)] text-[var(--danger)]"
        : s === "running" || s === "queued" || s === "medium" || s === "partial"
          ? "border-[#E9D4B5] bg-[var(--warn-bg)] text-[var(--warn)]"
          : "border-[var(--line)] bg-[var(--paper-warm)] text-[var(--ink-muted)]";
  return (
    <span className={`inline-flex shrink-0 items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${tone}`}>
      {status}
    </span>
  );
}

export default function ProjectWorkspacePage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;

  const [tab, setTab] = useState<WorkspaceTab>("overview");
  const [project, setProject] = useState<ProjectSummary | null>(null);
  const [sources, setSources] = useState<SourceListResponse["items"]>([]);
  const [documents, setDocuments] = useState<GeneratedDocumentSummary[]>([]);
  const [jobs, setJobs] = useState<JobResponse[]>([]);
  const [plans, setPlans] = useState<PlanResponse[]>([]);
  const [docTypes, setDocTypes] = useState<DocumentTypeSpec[]>([]);
  const [findings, setFindings] = useState<FindingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Add source state
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [urlInput, setUrlInput] = useState("");
  const [youtubeUrlInput, setYoutubeUrlInput] = useState("");
  const [textName, setTextName] = useState("");
  const [textContent, setTextContent] = useState("");
  const [sourceBusy, setSourceBusy] = useState(false);

  // Plan & generate state
  const [planRequest, setPlanRequest] = useState("");
  const [selectedDocType, setSelectedDocType] = useState("");
  const [selectedSourceIds, setSelectedSourceIds] = useState<string[]>([]);
  const [customization, setCustomization] =
    useState<DocumentCustomizationState>(DEFAULT_CUSTOMIZATION);
  const [expandedPlanId, setExpandedPlanId] = useState<string | null>(null);
  const [planBusy, setPlanBusy] = useState(false);

  // Generation state
  const [activeGenerationId, setActiveGenerationId] = useState<string | null>(null);
  const [generationErrors, setGenerationErrors] = useState<GenerationIssue[]>([]);

  const loadAll = useCallback(async () => {
    if (!projectId) return;
    setError(null);
    const [pRes, sRes, dRes, jRes, plRes, dtRes, fRes] = await Promise.all([
      apiFetch<ProjectSummary>(`/api/v1/projects/${projectId}`),
      listSources(projectId),
      listDocuments(projectId),
      listJobs(projectId, { limit: 20 }),
      listPlans(projectId),
      listDocumentTypes(),
      apiFetch<FindingItem[]>(`/api/v1/projects/${projectId}/consistency/findings`),
    ]);

    if (!pRes.ok) {
      if (pRes.status !== 401) setError(pRes.error.message);
      setLoading(false);
      return;
    }
    setProject(pRes.data);
    if (sRes.ok) setSources(sRes.data.items ?? []);
    if (dRes.ok) setDocuments(dRes.data.items ?? []);
    if (jRes.ok) setJobs(jRes.data.items ?? []);
    if (plRes.ok) setPlans(plRes.data.items ?? []);
    if (dtRes.ok) setDocTypes(dtRes.data.items ?? []);
    if (fRes.ok && Array.isArray(fRes.data)) setFindings(fRes.data);
    setLoading(false);
  }, [projectId]);

  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (!cancelled) void loadAll();
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [loadAll]);

  // Poll automatically only while real jobs are queued/running
  useEffect(() => {
    const hasActive = jobs.some((j) => j.status === "queued" || j.status === "running");
    if (!hasActive) return;
    const timer = window.setInterval(() => {
      void listJobs(projectId, { limit: 20 }).then((res) => {
        if (res.ok) setJobs(res.data.items ?? []);
      });
      void listDocuments(projectId).then((res) => {
        if (res.ok) setDocuments(res.data.items ?? []);
      });
    }, 2500);
    return () => window.clearInterval(timer);
  }, [jobs, projectId]);

  // Poll generation status while a generation is queued/running
  useEffect(() => {
    if (!activeGenerationId) return;
    const timer = window.setInterval(async () => {
      const res = await getGeneration(projectId, activeGenerationId);
      if (!res.ok) return;
      const gen = res.data;
      if (gen.status === "completed" || gen.status === "failed" || gen.status === "cancelled") {
        setActiveGenerationId(null);
        if (gen.status === "failed" || gen.status === "cancelled") {
          // Fetch generation errors
          const errRes = await getGenerationErrors(projectId, activeGenerationId);
          if (errRes.ok) {
            setGenerationErrors(errRes.data.items);
          }
        }
        void loadAll();
        return;
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [activeGenerationId, projectId, loadAll]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadFile) return;
    setSourceBusy(true);
    setError(null);
    setNotice(null);
    const res = await uploadSourceFile(projectId, uploadFile, uploadFile.name);
    setSourceBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setUploadFile(null);
    setNotice(`Uploaded "${res.data.display_name}".`);
    await loadAll();
  };

  const handleAddUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!urlInput.trim()) return;
    setSourceBusy(true);
    setError(null);
    setNotice(null);
    const res = await createWebpageSource(projectId, { url: urlInput.trim() });
    setSourceBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setUrlInput("");
    setNotice(`Added webpage "${res.data.display_name}".`);
    await loadAll();
  };

  const handleAddYouTube = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!youtubeUrlInput.trim()) return;
    setSourceBusy(true);
    setError(null);
    setNotice(null);
    const res = await createYouTubeSource(projectId, { url: youtubeUrlInput.trim() });
    setSourceBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setYoutubeUrlInput("");
    setNotice(`Added YouTube source "${res.data.display_name}".`);
    await loadAll();
  };

  const handleAddText = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!textContent.trim()) return;
    setSourceBusy(true);
    setError(null);
    setNotice(null);
    const res = await createTranscriptSource(projectId, {
      display_name: textName.trim() || "Technical notes",
      format: "text",
      content: textContent.trim(),
    });
    setSourceBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setTextName("");
    setTextContent("");
    setNotice(`Saved source "${res.data.display_name}".`);
    await loadAll();
  };

  const handleIndexSource = async (sourceId: string, name: string) => {
    setNotice(null);
    setError(null);
    const res = await submitJob(projectId, {
      job_type: "index_source",
      payload: { source_id: sourceId },
    });
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setNotice(`Queued indexing job for "${name}".`);
    setJobs((prev) => [res.data, ...prev]);
  };

  const handleDeleteSource = async (sourceId: string, name: string) => {
    if (!window.confirm(`Delete source "${name}"?`)) return;
    const res = await deleteSource(projectId, sourceId);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setSources((prev) => prev.filter((s) => s.source_id !== sourceId));
    setNotice(`Deleted "${name}".`);
  };

  const handleRetryJob = async (jobId: string) => {
    setError(null);
    const res = await retryJob(projectId, jobId);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setNotice(`Retrying job "${res.data.job_type}".`);
    setJobs((prev) => prev.map((j) => (j.job_id === jobId ? res.data : j)));
  };

  const handleCancelJob = async (jobId: string) => {
    setError(null);
    const res = await cancelJob(projectId, jobId);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setNotice(`Cancelled job "${res.data.job_type}".`);
    setJobs((prev) => prev.map((j) => (j.job_id === jobId ? res.data : j)));
  };

  const handleCreatePlan = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!planRequest.trim()) return;
    setPlanBusy(true);
    setError(null);
    setNotice(null);
    const body: PlanCreateRequest = {
      request_text: planRequest.trim(),
      source_ids: selectedSourceIds,
      detail_level: customization.detail_level,
      creation_spec: buildCreationSpecPayload(customization),
    };
    if (selectedDocType) body.document_type = selectedDocType;
    const res = await createPlan(projectId, body);
    setPlanBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setPlanRequest("");
    setPlans((prev) => [res.data, ...prev]);
    setNotice(`Created draft plan "${res.data.title}". Review and approve it to generate.`);
  };

  const handleApprovePlan = async (planId: string) => {
    setError(null);
    // Validate the plan before approval; surface validation errors inline.
    const valRes = await getPlanValidation(projectId, planId);
    if (valRes.ok) {
      const validation = valRes.data;
      if (!validation.valid && (validation.errors.length > 0 || validation.warnings.length > 0)) {
        const messages = [
          ...validation.errors.map((e) => e.message),
          ...validation.warnings.map((w) => w.message),
        ];
        setError(`Plan validation failed: ${messages.join("; ")}`);
        return;
      }
    }
    const res = await approvePlan(projectId, planId);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setPlans((prev) => prev.map((p) => (p.plan_id === planId ? res.data : p)));
    setNotice("Plan approved. You can now start background generation.");
  };

  const handleGenerate = async (planId: string) => {
    setError(null);
    const res = await startGeneration(projectId, planId, {
      retrieval_mode: "auto",
    });
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setActiveGenerationId(res.data.generation_id);
    setNotice("Queued document generation job. Progress updates automatically.");
  };

  const handleAnalyzeConsistency = async () => {
    setError(null);
    const res = await submitJob(projectId, {
      job_type: "consistency_analyze",
      payload: {},
    });
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setJobs((prev) => [res.data, ...prev]);
    setNotice("Queued consistency analysis job.");
  };

  const handleCancelGeneration = async () => {
    if (!activeGenerationId) return;
    setError(null);
    const res = await cancelGeneration(projectId, activeGenerationId);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setNotice("Generation cancelled.");
    setActiveGenerationId(null);
    setGenerationErrors([]);
  };

  const toggleSourceSelection = (sid: string) => {
    setSelectedSourceIds((prev) =>
      prev.includes(sid) ? prev.filter((id) => id !== sid) : [...prev, sid],
    );
  };

  const tabs: { id: WorkspaceTab; label: string }[] = [
    { id: "overview", label: "Overview" },
    { id: "sources", label: "Sources" },
    { id: "documents", label: "Documents" },
    { id: "intelligence", label: "Intelligence" },
  ];

  return (
    <AppShell
      title={project?.name ?? "Project workspace"}
      breadcrumbs={[
        { label: "Projects", href: "/projects" },
        { label: project?.name ?? "Loading…" },
      ]}
      headerActions={
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs font-medium text-[var(--ink-muted)] hover:bg-[var(--paper-warm)] hover:text-[var(--ink)]"
        >
          <UiIcon name="refresh" size={14} />
          Refresh
        </button>
      }
    >
      {/* Tabs */}
      <div
        role="tablist"
        aria-label="Project sections"
        className="mb-6 flex flex-wrap gap-1 border-b border-[var(--line)]"
      >
        {tabs.map((t) => {
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(t.id)}
              className={`-mb-px border-b-2 px-4 py-2.5 text-sm font-medium transition ${
                active
                  ? "border-[var(--accent)] text-[var(--accent)]"
                  : "border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </div>

      {notice && (
        <div
          role="status"
          className="mb-4 rounded-lg border border-[var(--accent-line)] bg-[var(--accent-pale)] px-4 py-2.5 text-sm text-[var(--accent)]"
        >
          {notice}
        </div>
      )}
      {error && (
        <div
          role="alert"
          className="mb-4 rounded-lg border border-[#E7C7C2] bg-[var(--danger-bg)] px-4 py-2.5 text-sm text-[var(--danger)]"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="h-40 animate-pulse rounded-xl border border-[var(--line)] bg-[var(--white)]" />
      ) : tab === "overview" ? (
        <div className="space-y-6">
          <div className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-6">
            <h2 className="font-editorial text-2xl font-normal text-[var(--ink)]">
              {project?.name}
            </h2>
            <p className="mt-2 max-w-2xl text-sm text-[var(--ink-muted)]">
              {project?.description || "Add a project description in Projects settings to give collaborators context."}
            </p>
            <div className="mt-5 grid grid-cols-1 gap-3 border-t border-[var(--line-light)] pt-5 sm:grid-cols-3">
              <div>
                <p className="text-xs font-medium text-[var(--ink-soft)]">Sources</p>
                <p className="font-mono-tech mt-0.5 text-xl font-semibold text-[var(--ink)]">
                  {sources.length}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium text-[var(--ink-soft)]">Generated documents</p>
                <p className="font-mono-tech mt-0.5 text-xl font-semibold text-[var(--ink)]">
                  {documents.length}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium text-[var(--ink-soft)]">Consistency findings</p>
                <p className="font-mono-tech mt-0.5 text-xl font-semibold text-[var(--ink)]">
                  {findings.length}
                </p>
              </div>
            </div>
            <div className="mt-5 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setTab("sources")}
                className="rounded-lg bg-[var(--accent)] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)]"
              >
                Add sources
              </button>
              <button
                type="button"
                onClick={() => setTab("documents")}
                className="rounded-lg border border-[var(--line)] bg-[var(--white)] px-3.5 py-2 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
              >
                Plan a document
              </button>
            </div>
          </div>

          <section aria-labelledby="recent-jobs-heading">
            <h3 id="recent-jobs-heading" className="mb-3 text-sm font-semibold text-[var(--ink)]">
              Background jobs
            </h3>
            {jobs.length === 0 ? (
              <p className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-5 text-sm text-[var(--ink-muted)]">
                No background jobs have been queued for this project yet.
              </p>
            ) : (
              <div className="divide-y divide-[var(--line-light)] rounded-xl border border-[var(--line)] bg-[var(--white)]">
                {jobs.slice(0, 8).map((job) => (
                  <div key={job.job_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                    <div className="min-w-0">
                      <p className="font-mono-tech text-xs font-medium text-[var(--ink)]">
                        {job.job_type}
                      </p>
                      <p className="text-xs text-[var(--ink-soft)]">
                        {job.progress_stage} · {formatRelativeDate(job.created_at)}
                      </p>
                      {job.error_message && (
                        <p className="mt-0.5 text-xs text-[var(--danger)]">{job.error_message}</p>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono-tech text-xs text-[var(--ink-muted)]">
                        {job.progress_percent}%
                      </span>
                      <StatusPill status={job.status} />
                      {job.status === "failed" && (
                        <button
                          type="button"
                          onClick={() => void handleRetryJob(job.job_id)}
                          className="rounded border border-[var(--line)] bg-[var(--paper)] px-1.5 py-0.5 text-[11px] text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
                        >
                          Retry
                        </button>
                      )}
                      {(job.status === "queued" || job.status === "running") && (
                        <button
                          type="button"
                          onClick={() => void handleCancelJob(job.job_id)}
                          className="rounded border border-[#E7C7C2] bg-[var(--paper)] px-1.5 py-0.5 text-[11px] text-[var(--danger)] hover:bg-[var(--danger-bg)]"
                        >
                          Cancel
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : tab === "sources" ? (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <form
              onSubmit={handleUpload}
              className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-4"
            >
              <h3 className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]">
                <UiIcon name="upload" size={15} />
                Upload file
              </h3>
              <p className="mt-1 text-xs text-[var(--ink-muted)]">PDF, DOCX, PPTX, XLSX, Markdown, code, or image.</p>
              <input
                type="file"
                aria-label="Choose source file"
                onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                className="mt-3 block w-full text-xs text-[var(--ink-muted)] file:mr-2 file:rounded-md file:border file:border-[var(--line)] file:bg-[var(--paper-warm)] file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-[var(--ink)]"
              />
              <button
                type="submit"
                disabled={!uploadFile || sourceBusy}
                className="mt-3 w-full rounded-lg bg-[var(--accent)] px-3 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
              >
                Upload source
              </button>
            </form>

            <form
              onSubmit={handleAddUrl}
              className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-4"
            >
              <h3 className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]">
                <UiIcon name="link" size={15} />
                Add webpage URL
              </h3>
              <p className="mt-1 text-xs text-[var(--ink-muted)]">Extract structured content from public documentation.</p>
              <input
                type="url"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="https://docs.example.com/spec"
                aria-label="Webpage URL"
                className="mt-3 w-full rounded-lg border border-[var(--line)] px-3 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              />
              <button
                type="submit"
                disabled={!urlInput.trim() || sourceBusy}
                className="mt-3 w-full rounded-lg border border-[var(--line)] bg-[var(--paper)] px-3 py-2 text-xs font-semibold text-[var(--ink)] hover:bg-[var(--paper-warm)] disabled:opacity-50"
              >
                Add URL
              </button>
            </form>

            <form
              onSubmit={handleAddYouTube}
              className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-4"
            >
              <h3 className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]">
                <UiIcon name="link" size={15} />
                Add YouTube video
              </h3>
              <p className="mt-1 text-xs text-[var(--ink-muted)]">Import transcript and metadata from a public YouTube video.</p>
              <input
                type="url"
                value={youtubeUrlInput}
                onChange={(e) => setYoutubeUrlInput(e.target.value)}
                placeholder="https://www.youtube.com/watch?v=..."
                aria-label="YouTube URL"
                className="mt-3 w-full rounded-lg border border-[var(--line)] px-3 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              />
              <button
                type="submit"
                disabled={!youtubeUrlInput.trim() || sourceBusy}
                className="mt-3 w-full rounded-lg border border-[var(--line)] bg-[var(--paper)] px-3 py-2 text-xs font-semibold text-[var(--ink)] hover:bg-[var(--paper-warm)] disabled:opacity-50"
              >
                Add YouTube
              </button>
            </form>

            <form
              onSubmit={handleAddText}
              className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-4"
            >
              <h3 className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]">
                <UiIcon name="file" size={15} />
                Paste technical notes
              </h3>
              <input
                type="text"
                value={textName}
                onChange={(e) => setTextName(e.target.value)}
                placeholder="Title (e.g. Architecture notes)"
                aria-label="Notes title"
                className="mt-2 w-full rounded-lg border border-[var(--line)] px-3 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              />
              <textarea
                rows={2}
                value={textContent}
                onChange={(e) => setTextContent(e.target.value)}
                placeholder="Paste specs, requirements, or transcript text…"
                aria-label="Notes content"
                className="mt-2 w-full rounded-lg border border-[var(--line)] px-3 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              />
              <button
                type="submit"
                disabled={!textContent.trim() || sourceBusy}
                className="mt-2 w-full rounded-lg border border-[var(--line)] bg-[var(--paper)] px-3 py-2 text-xs font-semibold text-[var(--ink)] hover:bg-[var(--paper-warm)] disabled:opacity-50"
              >
                Save notes
              </button>
            </form>
          </div>

          <section aria-labelledby="sources-list-heading">
            <h3 id="sources-list-heading" className="mb-3 text-sm font-semibold text-[var(--ink)]">
              Project sources ({sources.length})
            </h3>
            {sources.length === 0 ? (
              <p className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-6 text-sm text-[var(--ink-muted)]">
                No sources uploaded yet. Add a file, URL, or technical notes above.
              </p>
            ) : (
              <div className="divide-y divide-[var(--line-light)] rounded-xl border border-[var(--line)] bg-[var(--white)]">
                {sources.map((src) => (
                  <div key={src.source_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-[var(--ink)]">{src.display_name}</p>
                      <p className="font-mono-tech text-[11px] text-[var(--ink-soft)]">
                        {src.source_type} · {formatRelativeDate(src.created_at)}
                      </p>
                      {src.extraction_warnings && src.extraction_warnings.length > 0 && (
                        <p className="mt-1 text-xs text-[var(--warn)]">
                          {src.extraction_warnings[0]}
                        </p>
                      )}
                      {src.extraction_errors && src.extraction_errors.length > 0 && (
                        <p className="mt-1 text-xs text-[var(--danger)]">
                          {src.extraction_errors.map((e) => e.message).join("; ")}
                        </p>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusPill status={src.extraction_status} />
                      <button
                        type="button"
                        onClick={() => void handleIndexSource(src.source_id, src.display_name)}
                        className="rounded-md border border-[var(--line)] bg-[var(--paper)] px-2.5 py-1 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
                      >
                        Index
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDeleteSource(src.source_id, src.display_name)}
                        aria-label={`Delete ${src.display_name}`}
                        className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[var(--ink-soft)] hover:bg-[var(--danger-bg)] hover:text-[var(--danger)]"
                      >
                        <UiIcon name="trash" size={14} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : tab === "documents" ? (
        <div className="space-y-6">
          {/* Planning form */}
          <form
            onSubmit={handleCreatePlan}
            className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-5"
          >
            <h3 className="text-sm font-semibold text-[var(--ink)]">Plan a new document</h3>
            <p className="mt-1 text-xs text-[var(--ink-muted)]">
              Create a structured plan from your sources, review it, then generate the document in the background.
            </p>
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-[1fr_220px]">
              <input
                type="text"
                value={planRequest}
                onChange={(e) => setPlanRequest(e.target.value)}
                placeholder="e.g. Write a system architecture document covering database storage and queues"
                aria-label="Document request"
                className="w-full rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              />
              <select
                value={selectedDocType}
                onChange={(e) => setSelectedDocType(e.target.value)}
                aria-label="Document type"
                className="rounded-lg border border-[var(--line)] bg-[var(--white)] px-3 py-2 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              >
                <option value="">Auto-detect type</option>
                {docTypes.map((dt) => (
                  <option key={dt.document_type} value={dt.document_type}>
                    {dt.label || dt.document_type}
                  </option>
                ))}
              </select>
            </div>
            {sources.length > 0 && (
              <div className="mt-3">
                <p className="mb-1.5 text-xs font-medium text-[var(--ink-soft)]">Include sources</p>
                <div className="flex flex-wrap gap-2">
                  {sources.map((src) => {
                    const checked = selectedSourceIds.includes(src.source_id);
                    return (
                      <label
                        key={src.source_id}
                        className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${
                          checked
                            ? "border-[var(--accent-line)] bg-[var(--accent-pale)] font-medium text-[var(--accent)]"
                            : "border-[var(--line)] bg-[var(--paper)] text-[var(--ink-muted)]"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleSourceSelection(src.source_id)}
                          className="sr-only"
                        />
                        {src.display_name}
                      </label>
                    );
                  })}
                </div>
              </div>
            )}
            <CustomizeDocumentPanel value={customization} onChange={setCustomization} />
            <div className="mt-4">
              <button
                type="submit"
                disabled={!planRequest.trim() || planBusy}
                className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
              >
                {planBusy ? "Creating plan…" : "Create plan"}
              </button>
            </div>
          </form>

          {/* Plans list */}
          {plans.length > 0 && (
            <section aria-labelledby="plans-heading">
              <h3 id="plans-heading" className="mb-3 text-sm font-semibold text-[var(--ink)]">
                Plans ({plans.length})
              </h3>
              <div className="divide-y divide-[var(--line-light)] rounded-xl border border-[var(--line)] bg-[var(--white)]">
                {plans.map((pl) => {
                  const isExpanded = expandedPlanId === pl.plan_id;
                  return (
                    <div key={pl.plan_id}>
                      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5">
                        <div className="min-w-0">
                          <p className="text-sm font-medium text-[var(--ink)]">{pl.title}</p>
                          <p className="font-mono-tech text-[11px] text-[var(--ink-soft)]">
                            {pl.document_type}
                            {pl.sections ? ` · ${pl.sections.length} sections` : ""}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <StatusPill status={pl.status} />
                          {pl.sections && pl.sections.length > 0 && pl.status !== "approved" && (
                            <button
                              type="button"
                              onClick={() => setExpandedPlanId(isExpanded ? null : pl.plan_id)}
                              className="rounded-md border border-[var(--line)] bg-[var(--paper)] px-2.5 py-1 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
                            >
                              {isExpanded ? "Hide outline" : "Edit outline"}
                            </button>
                          )}
                          {pl.status !== "approved" ? (
                            <button
                              type="button"
                              onClick={() => void handleApprovePlan(pl.plan_id)}
                              className="rounded-md border border-[var(--accent-line)] bg-[var(--accent-pale)] px-2.5 py-1 text-xs font-semibold text-[var(--accent)] hover:bg-[#E1EEE6]"
                            >
                              Approve
                            </button>
                          ) : activeGenerationId ? (
                            <button
                              type="button"
                              onClick={() => void handleCancelGeneration()}
                              className="rounded-md border border-[#E7C7C2] bg-[var(--paper)] px-2.5 py-1 text-xs font-medium text-[var(--danger)] hover:bg-[var(--danger-bg)]"
                            >
                              Cancel generation
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => void handleGenerate(pl.plan_id)}
                              className="rounded-md bg-[var(--accent)] px-3 py-1 text-xs font-semibold text-white hover:bg-[var(--accent-hover)]"
                            >
                              Generate
                            </button>
                          )}
                        </div>
                      </div>
                      {isExpanded && pl.sections && (
                        <PlanOutlineEditor
                          projectId={projectId}
                          planId={pl.plan_id}
                          initialSections={pl.sections as unknown as EditablePlanSection[]}
                          onSaved={(updatedSections) => {
                            setPlans((prev) =>
                              prev.map((p) =>
                                p.plan_id === pl.plan_id
                                  ? { ...p, sections: updatedSections as unknown as PlanResponse["sections"] }
                                  : p,
                              ),
                            );
                          }}
                        />
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* Generated documents list */}
          <section aria-labelledby="docs-heading">
            <h3 id="docs-heading" className="mb-3 text-sm font-semibold text-[var(--ink)]">
              Generated documents ({documents.length})
            </h3>
            {generationErrors.length > 0 && (
              <div className="mb-4 rounded-lg border border-[#E7C7C2] bg-[var(--danger-bg)] px-4 py-2.5 text-sm text-[var(--danger)]">
                <p className="font-medium">Generation failed</p>
                <ul className="mt-1 space-y-1 text-xs">
                  {generationErrors.map((err) => (
                    <li key={err.code}>{err.message}</li>
                  ))}
                </ul>
                <button
                  type="button"
                  onClick={() => setGenerationErrors([])}
                  className="mt-2 text-xs underline"
                >
                  Dismiss
                </button>
              </div>
            )}
            {documents.length === 0 ? (
              <p className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-6 text-sm text-[var(--ink-muted)]">
                No documents generated yet. Create and approve a plan above to generate your first document.
              </p>
            ) : (
              <div className="divide-y divide-[var(--line-light)] rounded-xl border border-[var(--line)] bg-[var(--white)]">
                {documents.map((doc) => (
                  <div key={doc.document_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5">
                    <div className="min-w-0">
                      <Link
                        href={`/documents/${doc.document_id}?projectId=${projectId}`}
                        className="text-sm font-semibold text-[var(--ink)] hover:text-[var(--accent)]"
                      >
                        {doc.title}
                      </Link>
                      <p className="font-mono-tech text-[11px] text-[var(--ink-soft)]">
                        {doc.document_type} · v{doc.version} · {doc.section_count} sections
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusPill status={doc.status} />
                      <Link
                        href={`/documents/${doc.document_id}?projectId=${projectId}`}
                        className="inline-flex items-center gap-1 rounded-md border border-[var(--line)] bg-[var(--paper)] px-2.5 py-1 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
                      >
                        Open
                        <UiIcon name="arrow-right" size={12} />
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--line)] bg-[var(--white)] p-5">
            <div>
              <h3 className="text-sm font-semibold text-[var(--ink)]">Document intelligence</h3>
              <p className="mt-1 text-xs text-[var(--ink-muted)]">
                Run consistency analysis to detect conflicting specs, missing coverage, and stale claims.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void handleAnalyzeConsistency()}
                className="rounded-lg bg-[var(--accent)] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)]"
              >
                Run consistency check
              </button>
              <Link
                href={`/intelligence?projectId=${projectId}`}
                className="rounded-lg border border-[var(--line)] bg-[var(--white)] px-3.5 py-2 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
              >
                Open full workspace
              </Link>
            </div>
          </div>

          {findings.length === 0 ? (
            <p className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-6 text-sm text-[var(--ink-muted)]">
              No consistency findings recorded for this project yet.
            </p>
          ) : (
            <div className="divide-y divide-[var(--line-light)] rounded-xl border border-[var(--line)] bg-[var(--white)]">
              {findings.map((f) => (
                <div key={f.finding_id} className="px-4 py-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-medium text-[var(--ink)]">{f.category.replace(/_/g, " ")}</span>
                    <div className="flex items-center gap-1.5">
                      <StatusPill status={f.severity} />
                      <StatusPill status={f.status} />
                    </div>
                  </div>
                  <p className="mt-1 text-xs text-[var(--ink-muted)]">{f.explanation}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
