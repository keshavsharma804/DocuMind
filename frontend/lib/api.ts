export interface AuthUser {
  user_id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  created_at: string;
}

export interface ProjectSummary {
  project_id: string;
  name: string;
  description: string;
  archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface ApiErrorShape {
  code: string;
  message: string;
}

/* ------------------------------------------------------------------ */
/* Source / ingestion types (mirrors backend app/ingestion/schemas.py) */
/* ------------------------------------------------------------------ */

export type ExtractionStatus = "pending" | "processing" | "completed" | "partial" | "failed";

export interface SourceError {
  code: string;
  message: string;
}

export interface SourceResponse {
  source_id: string;
  project_id: string;
  source_type: string;
  original_filename: string | null;
  source_url: string | null;
  display_name: string;
  extraction_status: ExtractionStatus;
  extracted_at: string | null;
  metadata: Record<string, unknown>;
  extraction_warnings: string[];
  extraction_errors: SourceError[];
  content_hash: string | null;
  size_bytes: number | null;
  created_at: string;
  updated_at: string;
}

export interface SourceBlockResponse {
  block_id: string;
  source_id: string;
  block_type: string;
  content: string;
  order_index: number;
  heading_path: string[];
  metadata: Record<string, unknown>;
  provenance: Record<string, unknown>;
}

export interface SourceContentResponse {
  source: SourceResponse;
  blocks: SourceBlockResponse[];
}

export interface SourceListResponse {
  items: SourceResponse[];
  total: number;
}

export interface ExtractionJobResponse {
  job_id: string;
  source_id: string;
  status: string;
  error_code: string | null;
  error_message: string | null;
  warnings: string[];
  duration_ms: number | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface ExtractionStatusResponse {
  source_id: string;
  extraction_status: ExtractionStatus;
  extracted_at: string | null;
  extraction_warnings: string[];
  extraction_errors: SourceError[];
  jobs: ExtractionJobResponse[];
}

export interface YouTubeSourceRequest {
  url: string;
  display_name?: string;
  language?: string;
}

export interface WebpageSourceRequest {
  url: string;
  display_name?: string;
}

export interface TranscriptSourceRequest {
  content: string;
  format?: "auto" | "srt" | "vtt" | "text";
  display_name?: string;
}

/* ------------------------------------------------------------------ */
/* Planning types (mirrors backend app/planning/schemas.py)           */
/* ------------------------------------------------------------------ */

export type PlanStatus = "draft" | "needs_clarification" | "approved";
export type DetailLevel = "brief" | "standard" | "detailed" | "comprehensive";
export type TaskType =
  | "generate_from_prompt"
  | "generate_from_sources"
  | "transform_source"
  | "summarize_source"
  | "combine_sources"
  | "technical_documentation"
  | "research_report"
  | "create_structured_deliverables";
export type DiagramType =
  | "architecture"
  | "flowchart"
  | "sequence"
  | "er"
  | "class"
  | "data_flow"
  | "deployment";
export type OutputFormat = "markdown" | "html" | "json" | "docx" | "pdf";
export type DiagramPreference = "auto" | "none" | "requested";
export type IssueSeverity = "error" | "warning";

export interface SourceReference {
  source_id: string;
  block_id: string | null;
  locator: string | null;
}

export interface PlanSection {
  section_id: string;
  title: string;
  description: string;
  required: boolean;
  required_content: string[];
  expected_content_types: string[];
  source_references: SourceReference[];
}

export interface DiagramSuggestion {
  diagram_type: DiagramType;
  title: string;
  section_id: string;
  concepts: string[];
  rationale: string;
  required_source_references: SourceReference[];
  origin: "user_requested" | "auto_suggested";
}

export interface PlanConfiguration {
  audience: string;
  detail_level: DetailLevel;
  tone: string;
  language: string;
  document_type: string;
  output_format: OutputFormat;
  citation_required: boolean;
  diagram_preference: DiagramPreference;
  requested_diagram_types: DiagramType[];
  source_grounding_required: boolean;
  external_research_enabled: boolean;
  creation_spec: DocumentCreationSpec;
}

export interface DocumentCreationSpec {
  purpose: string | null;
  audience_preset: string | null;
  content_requirements: string[];
  writing_style: string;
  reading_level: string;
  terminology_preferences: string | null;
  additional_instructions: string | null;
  structure_mode: string;
}

export interface PlanCreateRequest {
  request_text: string;
  task_type?: TaskType;
  document_type?: string;
  title?: string;
  source_ids?: string[];
  audience?: string;
  detail_level?: DetailLevel;
  tone?: string;
  language?: string;
  output_format?: OutputFormat;
  citation_required?: boolean;
  diagram_preference?: DiagramPreference;
  requested_diagram_types?: DiagramType[];
  source_grounding_required?: boolean;
  external_research_enabled?: boolean;
  creation_spec?: DocumentCreationSpec | null;
}

export interface PlanConfigUpdate {
  document_type?: string;
  audience?: string;
  detail_level?: DetailLevel;
  tone?: string;
  language?: string;
  output_format?: OutputFormat;
  citation_required?: boolean;
  diagram_preference?: DiagramPreference;
  requested_diagram_types?: DiagramType[];
  source_grounding_required?: boolean;
  external_research_enabled?: boolean;
  creation_spec?: DocumentCreationSpec | null;
}

export interface PlanSectionsUpdate {
  sections: PlanSection[];
  title?: string;
  executive_summary?: string;
  suggested_diagrams?: DiagramSuggestion[];
}

export interface MissingInfoItem {
  item_id: string;
  description: string;
  category: string;
  impact: string;
  blocking: boolean;
  clarification_question: string | null;
  related_section_ids: string[];
  source_references: SourceReference[];
}

export interface Assumption {
  statement: string;
  rationale: string;
  origin: string;
}

export interface ValidationIssue {
  code: string;
  message: string;
  severity: IssueSeverity;
  section_id: string | null;
  source_id: string | null;
}

export interface ValidationResponse {
  plan_id: string;
  valid: boolean;
  errors: ValidationIssue[];
  warnings: ValidationIssue[];
}

export interface PlanResponse {
  plan_id: string;
  project_id: string;
  status: PlanStatus;
  current_revision: number;
  provider: string | null;
  model: string | null;
  created_at: string;
  updated_at: string;
  task_type: TaskType;
  document_type: string;
  title: string;
  executive_summary: string;
  target_audience: string;
  detail_level: DetailLevel;
  configuration: PlanConfiguration;
  sections: PlanSection[];
  expected_output_format: OutputFormat;
  suggested_diagrams: DiagramSuggestion[];
  missing_information: MissingInfoItem[];
  assumptions: Assumption[];
  information_provenance: {
    user_supplied: { statement: string; category: string }[];
    source_supported: { statement: string; source_id: string; block_id: string | null }[];
  };
  source_analysis: {
    selected_sources: { source_id: string; display_name: string; source_type: string; extraction_status: string; total_blocks: number }[];
    source_types: string[];
    conflicts: { conflict_id: string; conflict_type: string; attribute: string; description: string; statements: { source_id: string; block_id: string; statement: string }[]; affected_section_ids: string[]; severity: string }[];
    context_chars_used: number;
    context_truncated: boolean;
    excluded_source_ids: string[];
  };
  validation_rules: { rule_id: string; description: string; severity: string }[];
  clarification_questions: string[];
  classification: { task_reason: string; document_type_reason: string; ambiguous: boolean; unsupported_reason: string | null };
}

export interface PlanListResponse {
  items: PlanResponse[];
  total: number;
}

export interface PlanRevisionResponse {
  revision_id: string;
  plan_id: string;
  project_id: string;
  revision_number: number;
  action: string;
  provider: string | null;
  model: string | null;
  created_at: string;
  snapshot: PlanResponse;
}

export interface PlanRevisionListResponse {
  items: PlanRevisionResponse[];
  total: number;
}

export interface DocumentTypeSpec {
  document_type: string;
  label: string;
  description: string;
  task_types: string[];
}

export interface DocumentTypeListResponse {
  items: DocumentTypeSpec[];
  total: number;
  task_types: string[];
}

/* ------------------------------------------------------------------ */
/* Generation types (mirrors backend app/generation/schemas.py)        */
/* ------------------------------------------------------------------ */

export type DocumentGenerationStatus = "pending" | "running" | "completed" | "partial" | "failed" | "cancelled";
export type SectionStatus = "pending" | "generated" | "validated" | "failed" | "skipped";
export type GenerationStage =
  | "validating_plan"
  | "loading_sources"
  | "extracting_knowledge"
  | "indexing_evidence"
  | "generating_sections"
  | "validating"
  | "assembling"
  | "completed"
  | "cancelled"
  | "failed";

export interface TokenUsage {
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated: boolean;
  cost_usd: number | null;
  calls: number;
}

export interface EvidenceReference {
  source_id: string;
  block_id: string;
  locator: string | null;
  excerpt: string;
}

export interface SectionValidation {
  valid: boolean;
  errors: { code: string; message: string; severity: string; section_id: string | null; block_id: string | null; item_id: string | null }[];
  warnings: { code: string; message: string; severity: string; section_id: string | null; block_id: string | null; item_id: string | null }[];
}

export interface SectionGenerationMetadata {
  provider: string | null;
  model: string | null;
  attempts: number;
  duration_ms: number;
  usage: TokenUsage;
  retried: boolean;
  explanation_allowed: boolean;
}

export interface GenerationProgress {
  stage: GenerationStage;
  total_sections: number;
  completed_sections: number;
  failed_sections: number;
  current_section_id: string | null;
  updated_at: string;
}

export interface SectionFailure {
  section_id: string;
  title: string;
  error_code: string;
  message: string;
  attempts: number;
  validation_errors: SectionValidation["errors"];
}

export interface RetryRecord {
  section_id: string;
  attempt: number;
  error_code: string;
  message: string;
}

export interface DocumentValidationSummary {
  valid: boolean;
  structural_valid: boolean;
  schema_valid: boolean;
  errors: SectionValidation["errors"];
  warnings: SectionValidation["warnings"];
  required_section_coverage: number;
  factual_support_rate: number;
  citation_correctness: number;
  unsupported_claim_rate: number;
  source_coverage: number;
  duplicate_content_rate: number;
  preserved_conflicts: number;
  required_section_count: number;
  required_sections_generated: number;
}

export interface GenerationMetadata {
  provider: string | null;
  model: string | null;
  duration_ms: number;
  usage: TokenUsage;
  provider_calls: number;
  batch_count: number;
  knowledge_item_count: number;
  knowledge_conflict_count: number;
  section_count: number;
  failed_section_ids: string[];
  retried_sections: string[];
  options: GenerationEffectiveOptions;
  stage_timings_ms: Record<string, number>;
  retrieval: Record<string, unknown> | null;
}

export interface GenerationEffectiveOptions {
  audience: string;
  detail_level: DetailLevel;
  tone: string;
  language: string;
  document_type: string;
  output_format: OutputFormat;
  citation_required: boolean;
  source_grounding_required: boolean;
  allow_explanations: boolean;
  diagram_preference: DiagramPreference;
  requested_diagram_types: DiagramType[];
  purpose: string | null;
  audience_preset: string | null;
  content_requirements: string[];
  writing_style: string;
  reading_level: string;
  terminology_preferences: string | null;
  additional_instructions: string | null;
  structure_mode: string;
  depth_profile: Record<string, unknown> | null;
}

export interface GenerationIssue {
  code: string;
  message: string;
  severity: string;
  stage: string | null;
  section_id: string | null;
  source_id: string | null;
  retryable: boolean | null;
  attempts: number | null;
  provider: string | null;
}

export interface GenerationReport {
  status: DocumentGenerationStatus;
  stage: GenerationStage;
  provider: string | null;
  model: string | null;
  total_sections: number;
  completed_sections: number;
  failed_sections: SectionFailure[];
  skipped_section_ids: string[];
  retries: RetryRecord[];
  selected_source_ids: string[];
  knowledge_item_count: number;
  knowledge_conflict_count: number;
  batch_count: number;
  usage: TokenUsage;
  duration_ms: number;
  options: GenerationEffectiveOptions;
  validation: DocumentValidationSummary | null;
  errors: GenerationIssue[];
  document_id: string | null;
  document_version: number | null;
  generated_at: string;
  retrieval: Record<string, unknown> | null;
}

export interface GenerationStartRequest {
  allow_explanations?: boolean | null;
  target_section_ids?: string[] | null;
  retrieval_mode?: "auto" | "lexical" | "dense" | "sparse" | "hybrid" | "hybrid_rerank" | "hybrid_corrective";
}

export interface GenerationJobResponse {
  generation_id: string;
  project_id: string;
  plan_id: string;
  status: DocumentGenerationStatus;
  stage: GenerationStage;
  provider: string | null;
  model: string | null;
  progress: GenerationProgress;
  options: GenerationEffectiveOptions;
  usage: TokenUsage;
  report: GenerationReport | null;
  errors: GenerationIssue[];
  error_code: string | null;
  error_message: string | null;
  cancel_requested: boolean;
  document_id: string | null;
  document_version: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
}

export interface GenerationListResponse {
  items: GenerationJobResponse[];
  total: number;
}

export interface GeneratedSectionResponse {
  generation_id: string;
  project_id: string;
  section_id: string;
  order_index: number;
  title: string;
  section_type: string;
  status: SectionStatus;
  blocks: unknown[];
  subsections: unknown[];
  evidence_refs: EvidenceReference[];
  citation_ids: string[];
  validation: SectionValidation;
  metadata: SectionGenerationMetadata;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface GeneratedSectionListResponse {
  items: GeneratedSectionResponse[];
  total: number;
}

export interface KnowledgeExtractionResponse {
  extraction_id: string;
  generation_id: string;
  project_id: string;
  status: string;
  provider: string | null;
  model: string | null;
  usage: TokenUsage;
  errors: GenerationIssue[];
  duration_ms: number;
  created_at: string;
  updated_at: string;
}

export interface GenerationErrorListResponse {
  items: GenerationIssue[];
  total: number;
}

export interface GeneratedDocumentSummary {
  document_id: string;
  project_id: string;
  plan_id: string;
  generation_id: string;
  version: number;
  status: string;
  schema_version: string;
  title: string;
  document_type: string;
  section_count: number;
  valid: boolean;
  provider: string | null;
  model: string | null;
  created_at: string;
}

export interface GeneratedDocumentListResponse {
  items: GeneratedDocumentSummary[];
  total: number;
}

/* ------------------------------------------------------------------ */
/* Background job types (mirrors backend app/jobs/schemas.py)          */
/* ------------------------------------------------------------------ */

export type JobType = "ingest_source" | "index_source" | "generate_document" | "consistency_analyze" | "export_document";
export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface JobSubmitRequest {
  job_type: JobType;
  payload: Record<string, unknown>;
  idempotency_key?: string;
  max_attempts?: number;
}

export interface JobResponse {
  job_id: string;
  project_id: string;
  job_type: JobType;
  status: JobStatus;
  progress_percent: number;
  progress_stage: string;
  idempotency_key: string | null;
  attempts: number;
  max_attempts: number;
  result: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  heartbeat_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface JobListResponse {
  items: JobResponse[];
  total: number;
}

export interface JobResultResponse {
  job_id: string;
  project_id: string;
  job_type: JobType;
  status: JobStatus;
  result: Record<string, unknown>;
}

export interface JobReconcileResponse {
  reconciled_count: number;
  job_ids: string[];
}

/* ------------------------------------------------------------------ */
/* Document / section types (mirrors backend app/documents/schemas.py) */
/* ------------------------------------------------------------------ */

export type ContentOrigin = "ai_generated" | "user_edited" | "source_derived" | "accepted_proposal";
export type ExportFormat = "md" | "docx" | "pdf";

export interface DocumentSectionDetail {
  document_id: string;
  document_version: number;
  section_id: string;
  order_index: number;
  title: string;
  section_type: string;
  content_origin: ContentOrigin;
  text: string;
  rich_content: Record<string, unknown> | null;
  blocks: Record<string, unknown>[];
  evidence_refs: Record<string, unknown>[];
  citation_ids: string[];
  metadata: Record<string, unknown>;
}

export interface DocumentSectionListResponse {
  document_id: string;
  plan_id: string;
  version: number;
  title: string;
  document_type: string;
  items: DocumentSectionDetail[];
  total: number;
}

export interface SectionEditRequest {
  expected_version: number;
  content: string | null;
  rich_content: Record<string, unknown> | null;
  title: string | null;
  diagram_specs: Record<string, Record<string, unknown>> | null;
  change_summary: string;
}

export interface SectionEditResponse {
  document_id: string;
  previous_document_id: string;
  plan_id: string;
  previous_version: number;
  version: number;
  section_id: string;
  content_origin: ContentOrigin;
  preserved_sections: number;
  section: DocumentSectionDetail;
  created_at: string;
}

export interface SectionRevisionRecord {
  revision_id: string;
  document_id: string;
  document_version: number;
  section_id: string;
  origin: ContentOrigin;
  content_text: string;
  proposal_id: string | null;
  change_summary: string;
  created_at: string;
}

export interface SectionRevisionListResponse {
  document_id: string;
  section_id: string;
  items: SectionRevisionRecord[];
  total: number;
}

export interface ExportArtifactResponse {
  export_id: string;
  project_id: string;
  document_id: string;
  document_version: number;
  format: ExportFormat;
  filename: string;
  media_type: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
  download_url: string;
}

/* ------------------------------------------------------------------ */
/* API client helpers                                                  */
/* ------------------------------------------------------------------ */

export function getCsrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((entry) => entry.startsWith("dm_csrf="));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

export function tourStorageKey(userId: string): string {
  return `documind:tour_completed:${userId}`;
}

export function isTourCompleted(userId: string): boolean {
  if (typeof window === "undefined") return true;
  try {
    return window.localStorage.getItem(tourStorageKey(userId)) === "true";
  } catch {
    return false;
  }
}

export function setTourCompleted(userId: string, completed = true): void {
  if (typeof window === "undefined") return;
  try {
    if (completed) {
      window.localStorage.setItem(tourStorageKey(userId), "true");
    } else {
      window.localStorage.removeItem(tourStorageKey(userId));
    }
  } catch {
    // Ignore storage failures cleanly.
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<{ ok: true; status: number; data: T } | { ok: false; status: number; error: ApiErrorShape }> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrf = getCsrfToken();
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  try {
    const response = await fetch(path, {
      ...options,
      headers,
      credentials: "same-origin",
      cache: "no-store",
    });

    if (response.status === 204) {
      return { ok: true, status: 204, data: undefined as T };
    }

    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
      ? await response.json().catch(() => null)
      : null;

    if (!response.ok) {
      const msg =
        payload?.error?.message ||
        (typeof payload?.detail === "string" ? payload.detail : null) ||
        `Request failed (${response.status}).`;
      const code = payload?.error?.code || `http_${response.status}`;
      return { ok: false, status: response.status, error: { code, message: msg } };
    }

    return { ok: true, status: response.status, data: payload as T };
  } catch {
    return {
      ok: false,
      status: 0,
      error: {
        code: "network_error",
        message: "Unable to reach the server. Check your connection and try again.",
      },
    };
  }
}

/* ================================================================== */
/* Ingestion helpers                                                  */
/* ================================================================== */

export async function uploadSourceFile(
  projectId: string,
  file: File,
  displayName?: string,
): Promise<{ ok: true; data: SourceResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  const form = new FormData();
  form.append("file", file);
  if (displayName) form.append("display_name", displayName);
  return apiFetch<SourceResponse>(`/api/v1/projects/${projectId}/sources/upload`, {
    method: "POST",
    body: form,
  });
}

export async function createYouTubeSource(
  projectId: string,
  payload: YouTubeSourceRequest,
): Promise<{ ok: true; data: SourceResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<SourceResponse>(`/api/v1/projects/${projectId}/sources/youtube`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function createWebpageSource(
  projectId: string,
  payload: WebpageSourceRequest,
): Promise<{ ok: true; data: SourceResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<SourceResponse>(`/api/v1/projects/${projectId}/sources/webpage`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function createTranscriptSource(
  projectId: string,
  payload: TranscriptSourceRequest,
): Promise<{ ok: true; data: SourceResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<SourceResponse>(`/api/v1/projects/${projectId}/sources/transcript`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function listSources(
  projectId: string,
): Promise<{ ok: true; data: SourceListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<SourceListResponse>(`/api/v1/projects/${projectId}/sources`);
}

export async function getSourceStatus(
  projectId: string,
  sourceId: string,
): Promise<{ ok: true; data: ExtractionStatusResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<ExtractionStatusResponse>(`/api/v1/projects/${projectId}/sources/${sourceId}/status`);
}

export async function getSourceContent(
  projectId: string,
  sourceId: string,
): Promise<{ ok: true; data: SourceContentResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<SourceContentResponse>(`/api/v1/projects/${projectId}/sources/${sourceId}/content`);
}

export async function deleteSource(
  projectId: string,
  sourceId: string,
): Promise<{ ok: true; status: number } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<void>(`/api/v1/projects/${projectId}/sources/${sourceId}`, {
    method: "DELETE",
  });
}

/* ================================================================== */
/* Planning helpers                                                   */
/* ================================================================== */

export async function listDocumentTypes(): Promise<{
  ok: true;
  data: DocumentTypeListResponse;
} | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<DocumentTypeListResponse>("/api/v1/document-types");
}

export async function createPlan(
  projectId: string,
  payload: PlanCreateRequest,
): Promise<{ ok: true; data: PlanResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<PlanResponse>(`/api/v1/projects/${projectId}/plans`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function listPlans(
  projectId: string,
): Promise<{ ok: true; data: PlanListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<PlanListResponse>(`/api/v1/projects/${projectId}/plans`);
}

export async function getPlan(
  projectId: string,
  planId: string,
): Promise<{ ok: true; data: PlanResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<PlanResponse>(`/api/v1/projects/${projectId}/plans/${planId}`);
}

export async function updatePlanConfig(
  projectId: string,
  planId: string,
  payload: PlanConfigUpdate,
): Promise<{ ok: true; data: PlanResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<PlanResponse>(`/api/v1/projects/${projectId}/plans/${planId}/config`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function updatePlanSections(
  projectId: string,
  planId: string,
  payload: PlanSectionsUpdate,
): Promise<{ ok: true; data: PlanResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<PlanResponse>(`/api/v1/projects/${projectId}/plans/${planId}/sections`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function approvePlan(
  projectId: string,
  planId: string,
): Promise<{ ok: true; data: PlanResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<PlanResponse>(`/api/v1/projects/${projectId}/plans/${planId}/approve`, {
    method: "POST",
  });
}

export async function getPlanValidation(
  projectId: string,
  planId: string,
): Promise<{ ok: true; data: ValidationResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<ValidationResponse>(`/api/v1/projects/${projectId}/plans/${planId}/validation`);
}

export async function listPlanRevisions(
  projectId: string,
  planId: string,
): Promise<{ ok: true; data: PlanRevisionListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<PlanRevisionListResponse>(`/api/v1/projects/${projectId}/plans/${planId}/revisions`);
}

/* ================================================================== */
/* Generation helpers                                                 */
/* ================================================================== */

export async function startGeneration(
  projectId: string,
  planId: string,
  payload: GenerationStartRequest | null = null,
): Promise<{ ok: true; data: GenerationJobResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<GenerationJobResponse>(
    `/api/v1/projects/${projectId}/plans/${planId}/generations`,
    { method: "POST", body: JSON.stringify(payload ?? {}) },
  );
}

export async function listGenerations(
  projectId: string,
): Promise<{ ok: true; data: GenerationListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<GenerationListResponse>(`/api/v1/projects/${projectId}/generations`);
}

export async function getGeneration(
  projectId: string,
  generationId: string,
): Promise<{ ok: true; data: GenerationJobResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<GenerationJobResponse>(`/api/v1/projects/${projectId}/generations/${generationId}`);
}

export async function listGenerationSections(
  projectId: string,
  generationId: string,
): Promise<{ ok: true; data: GeneratedSectionListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<GeneratedSectionListResponse>(
    `/api/v1/projects/${projectId}/generations/${generationId}/sections`,
  );
}

export async function getGenerationErrors(
  projectId: string,
  generationId: string,
): Promise<{ ok: true; data: GenerationErrorListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<GenerationErrorListResponse>(
    `/api/v1/projects/${projectId}/generations/${generationId}/errors`,
  );
}

export async function cancelGeneration(
  projectId: string,
  generationId: string,
): Promise<{ ok: true; data: GenerationJobResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<GenerationJobResponse>(
    `/api/v1/projects/${projectId}/generations/${generationId}/cancel`,
    { method: "POST" },
  );
}

export async function listDocuments(
  projectId: string,
): Promise<{ ok: true; data: GeneratedDocumentListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<GeneratedDocumentListResponse>(`/api/v1/projects/${projectId}/documents`);
}

/* ================================================================== */
/* Background job helpers                                             */
/* ================================================================== */

export async function listJobs(
  projectId: string,
  opts?: { status?: string; job_type?: string; limit?: number; offset?: number },
): Promise<{ ok: true; data: JobListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  const search = new URLSearchParams();
  if (opts?.status) search.set("status", opts.status);
  if (opts?.job_type) search.set("job_type", opts.job_type);
  if (opts?.limit !== undefined) search.set("limit", String(opts.limit));
  if (opts?.offset !== undefined) search.set("offset", String(opts.offset));
  const qs = search.toString() ? `?${search}` : "";
  return apiFetch<JobListResponse>(`/api/v1/projects/${projectId}/jobs${qs}`);
}

export async function submitJob(
  projectId: string,
  payload: JobSubmitRequest,
): Promise<{ ok: true; data: JobResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<JobResponse>(`/api/v1/projects/${projectId}/jobs`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getJob(
  projectId: string,
  jobId: string,
): Promise<{ ok: true; data: JobResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<JobResponse>(`/api/v1/projects/${projectId}/jobs/${jobId}`);
}

export async function retryJob(
  projectId: string,
  jobId: string,
): Promise<{ ok: true; data: JobResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<JobResponse>(`/api/v1/projects/${projectId}/jobs/${jobId}/retry`, {
    method: "POST",
  });
}

export async function cancelJob(
  projectId: string,
  jobId: string,
): Promise<{ ok: true; data: JobResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<JobResponse>(`/api/v1/projects/${projectId}/jobs/${jobId}/cancel`, {
    method: "POST",
  });
}

/* ================================================================== */
/* Document / section helpers                                         */
/* ================================================================== */

export async function listDocumentSections(
  projectId: string,
  documentId: string,
): Promise<{ ok: true; data: DocumentSectionListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<DocumentSectionListResponse>(
    `/api/v1/projects/${projectId}/documents/${documentId}/sections`,
  );
}

export async function editDocumentSection(
  projectId: string,
  documentId: string,
  sectionId: string,
  payload: SectionEditRequest,
): Promise<{ ok: true; data: SectionEditResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<SectionEditResponse>(
    `/api/v1/projects/${projectId}/documents/${documentId}/sections/${sectionId}`,
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}

export async function listSectionRevisions(
  projectId: string,
  documentId: string,
  sectionId: string,
): Promise<{ ok: true; data: SectionRevisionListResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<SectionRevisionListResponse>(
    `/api/v1/projects/${projectId}/documents/${documentId}/sections/${sectionId}/revisions`,
  );
}

export async function createDocumentExport(
  projectId: string,
  documentId: string,
  fmt: ExportFormat = "md",
): Promise<{ ok: true; data: ExportArtifactResponse } | { ok: false; error: ApiErrorShape; status: number }> {
  return apiFetch<ExportArtifactResponse>(
    `/api/v1/projects/${projectId}/documents/${documentId}/export?format=${encodeURIComponent(fmt)}`,
    { method: "POST" },
  );
}

/* ------------------------------------------------------------------ */
export function formatRelativeDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const diffMs = Date.now() - date.getTime();
  const mins = Math.floor(diffMs / 60_000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}
