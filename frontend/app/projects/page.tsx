"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { UiIcon } from "@/components/ui-icons";
import { apiFetch, formatRelativeDate, ProjectSummary } from "@/lib/api";

interface ProjectListPayload {
  items: ProjectSummary[];
  total: number;
}

export default function ProjectsPage() {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  // Create modal
  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  // Rename modal
  const [editing, setEditing] = useState<ProjectSummary | null>(null);
  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editBusy, setEditBusy] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);

  // Delete confirmation modal
  const [deleting, setDeleting] = useState<ProjectSummary | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiFetch<ProjectListPayload>("/api/v1/projects").then((res) => {
      if (cancelled) return;
      if (!res.ok) {
        if (res.status !== 401) setError(res.error.message);
        setLoading(false);
        return;
      }
      setProjects(res.data.items);
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return projects;
    return projects.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        p.description.toLowerCase().includes(q),
    );
  }, [projects, search]);

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!newName.trim()) {
      setCreateError("Enter a project name.");
      return;
    }
    setCreateBusy(true);
    setCreateError(null);
    const res = await apiFetch<ProjectSummary>("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify({
        name: newName.trim(),
        description: newDescription.trim(),
      }),
    });
    setCreateBusy(false);
    if (!res.ok) {
      setCreateError(res.error.message);
      return;
    }
    setProjects((prev) => [res.data, ...prev]);
    setNewName("");
    setNewDescription("");
    setCreateOpen(false);
  };

  const handleRename = async (event: React.FormEvent) => {
    if (!editing) return;
    event.preventDefault();
    if (!editName.trim()) {
      setEditError("Project name cannot be empty.");
      return;
    }
    setEditBusy(true);
    setEditError(null);
    const res = await apiFetch<ProjectSummary>(`/api/v1/projects/${editing.project_id}`, {
      method: "PATCH",
      body: JSON.stringify({
        name: editName.trim(),
        description: editDescription.trim(),
      }),
    });
    setEditBusy(false);
    if (!res.ok) {
      setEditError(res.error.message);
      return;
    }
    setProjects((prev) =>
      prev.map((p) => (p.project_id === res.data.project_id ? res.data : p)),
    );
    setEditing(null);
  };

  const handleDelete = async () => {
    if (!deleting) return;
    setDeleteBusy(true);
    const res = await apiFetch<void>(`/api/v1/projects/${deleting.project_id}`, {
      method: "DELETE",
    });
    setDeleteBusy(false);
    if (res.ok) {
      setProjects((prev) => prev.filter((p) => p.project_id !== deleting.project_id));
      setDeleting(null);
    } else {
      setError(res.error.message);
      setDeleting(null);
    }
  };

  return (
    <AppShell
      title="Projects"
      autoShowTour
      headerActions={
        <button
          type="button"
          onClick={() => {
            setCreateError(null);
            setCreateOpen(true);
          }}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 py-2 text-sm font-semibold text-white transition hover:bg-[var(--accent-hover)]"
        >
          <UiIcon name="plus" size={16} />
          New project
        </button>
      }
    >
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="font-editorial text-2xl font-normal tracking-tight text-[var(--ink)] sm:text-3xl">
            Your documentation workspaces
          </h2>
          <p className="mt-1 text-sm text-[var(--ink-muted)]">
            Every project keeps its own isolated sources, generated documents, and consistency history.
          </p>
        </div>

        {projects.length > 0 && (
          <div className="relative w-full sm:w-64">
            <UiIcon
              name="search"
              size={15}
              className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-[var(--ink-soft)]"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter projects…"
              aria-label="Filter projects"
              className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] py-2 pr-3 pl-9 text-sm text-[var(--ink)] placeholder:text-[var(--ink-soft)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
            />
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="mb-5 rounded-lg border border-[#E7C7C2] bg-[var(--danger-bg)] px-4 py-3 text-sm text-[var(--danger)]"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-36 animate-pulse rounded-xl border border-[var(--line)] bg-[var(--white)] p-5"
            />
          ))}
        </div>
      ) : projects.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[var(--line)] bg-[var(--white)] px-6 py-14 text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl border border-[var(--accent-line)] bg-[var(--accent-pale)] text-[var(--accent)]">
            <UiIcon name="folder" size={22} />
          </div>
          <h3 className="text-lg font-semibold text-[var(--ink)]">Create your first project</h3>
          <p className="mx-auto mt-1.5 max-w-md text-sm text-[var(--ink-muted)]">
            Group technical specifications, PDFs, webpages, and generated documentation for one
            system inside a project workspace.
          </p>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="mt-5 inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)]"
          >
            <UiIcon name="plus" size={16} />
            Create project
          </button>
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-xl border border-[var(--line)] bg-[var(--white)] px-5 py-10 text-center text-sm text-[var(--ink-muted)]">
          No projects match &ldquo;{search}&rdquo;.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.map((project) => (
            <article
              key={project.project_id}
              className="flex flex-col justify-between rounded-xl border border-[var(--line)] bg-[var(--white)] p-5 shadow-[var(--shadow-xs)] transition hover:border-[#CBCAC0]"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <Link
                    href={`/projects/${project.project_id}`}
                    className="min-w-0 flex-1 text-base font-semibold text-[var(--ink)] hover:text-[var(--accent)]"
                  >
                    {project.name}
                  </Link>
                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      onClick={() => {
                        setEditing(project);
                        setEditName(project.name);
                        setEditDescription(project.description);
                        setEditError(null);
                      }}
                      aria-label={`Rename ${project.name}`}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[var(--ink-soft)] hover:bg-[var(--paper-warm)] hover:text-[var(--ink)]"
                    >
                      <UiIcon name="edit" size={14} />
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeleting(project)}
                      aria-label={`Delete ${project.name}`}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[var(--ink-soft)] hover:bg-[var(--danger-bg)] hover:text-[var(--danger)]"
                    >
                      <UiIcon name="trash" size={14} />
                    </button>
                  </div>
                </div>
                <p className="mt-2 line-clamp-2 text-sm text-[var(--ink-muted)]">
                  {project.description || "No description provided yet."}
                </p>
              </div>

              <div className="mt-5 flex items-center justify-between border-t border-[var(--line-light)] pt-3">
                <span className="font-mono-tech text-[11px] text-[var(--ink-soft)]">
                  Updated {formatRelativeDate(project.updated_at)}
                </span>
                <Link
                  href={`/projects/${project.project_id}`}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--accent)] hover:underline"
                >
                  Open
                  <UiIcon name="arrow-right" size={13} />
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Create project dialog */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-project-title"
        >
          <button
            type="button"
            aria-label="Close dialog"
            onClick={() => setCreateOpen(false)}
            className="fixed inset-0 bg-[#1F211D]/30 backdrop-blur-[2px]"
          />
          <form
            onSubmit={handleCreate}
            className="dm-modal-enter relative z-10 w-full max-w-md rounded-2xl border border-[var(--line)] bg-[var(--white)] p-6 shadow-[var(--shadow-modal)]"
          >
            <h2 id="create-project-title" className="text-lg font-semibold text-[var(--ink)]">
              Create project
            </h2>
            <p className="mt-1 text-sm text-[var(--ink-muted)]">
              Name the system or documentation effort this workspace covers.
            </p>
            {createError && (
              <p role="alert" className="mt-3 rounded-lg bg-[var(--danger-bg)] px-3 py-2 text-xs text-[var(--danger)]">
                {createError}
              </p>
            )}
            <div className="mt-4 space-y-3.5">
              <div>
                <label htmlFor="new-project-name" className="mb-1 block text-sm font-medium text-[var(--ink)]">
                  Project name
                </label>
                <input
                  id="new-project-name"
                  type="text"
                  required
                  autoFocus
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="e.g. Payments Platform"
                  className="w-full rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
                />
              </div>
              <div>
                <label htmlFor="new-project-desc" className="mb-1 block text-sm font-medium text-[var(--ink)]">
                  Description <span className="font-normal text-[var(--ink-soft)]">(optional)</span>
                </label>
                <textarea
                  id="new-project-desc"
                  rows={3}
                  value={newDescription}
                  onChange={(e) => setNewDescription(e.target.value)}
                  placeholder="Short context on what sources and specs belong here."
                  className="w-full rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
                />
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm font-medium text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={createBusy}
                className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
              >
                {createBusy ? "Creating…" : "Create project"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Rename project dialog */}
      {editing && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="rename-project-title"
        >
          <button
            type="button"
            aria-label="Close dialog"
            onClick={() => setEditing(null)}
            className="fixed inset-0 bg-[#1F211D]/30 backdrop-blur-[2px]"
          />
          <form
            onSubmit={handleRename}
            className="dm-modal-enter relative z-10 w-full max-w-md rounded-2xl border border-[var(--line)] bg-[var(--white)] p-6 shadow-[var(--shadow-modal)]"
          >
            <h2 id="rename-project-title" className="text-lg font-semibold text-[var(--ink)]">
              Edit project
            </h2>
            {editError && (
              <p role="alert" className="mt-3 rounded-lg bg-[var(--danger-bg)] px-3 py-2 text-xs text-[var(--danger)]">
                {editError}
              </p>
            )}
            <div className="mt-4 space-y-3.5">
              <div>
                <label htmlFor="edit-project-name" className="mb-1 block text-sm font-medium text-[var(--ink)]">
                  Project name
                </label>
                <input
                  id="edit-project-name"
                  type="text"
                  required
                  autoFocus
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className="w-full rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
                />
              </div>
              <div>
                <label htmlFor="edit-project-desc" className="mb-1 block text-sm font-medium text-[var(--ink)]">
                  Description
                </label>
                <textarea
                  id="edit-project-desc"
                  rows={3}
                  value={editDescription}
                  onChange={(e) => setEditDescription(e.target.value)}
                  className="w-full rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
                />
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditing(null)}
                className="rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm font-medium text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={editBusy}
                className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
              >
                {editBusy ? "Saving…" : "Save changes"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Delete confirmation dialog */}
      {deleting && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-project-title"
        >
          <button
            type="button"
            aria-label="Close dialog"
            onClick={() => setDeleting(null)}
            className="fixed inset-0 bg-[#1F211D]/30 backdrop-blur-[2px]"
          />
          <div className="dm-modal-enter relative z-10 w-full max-w-md rounded-2xl border border-[var(--line)] bg-[var(--white)] p-6 shadow-[var(--shadow-modal)]">
            <h2 id="delete-project-title" className="text-lg font-semibold text-[var(--ink)]">
              Delete &ldquo;{deleting.name}&rdquo;?
            </h2>
            <p className="mt-2 text-sm text-[var(--ink-muted)]">
              This permanently removes the project and its associated metadata. This action cannot
              be undone.
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeleting(null)}
                className="rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm font-medium text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleDelete}
                disabled={deleteBusy}
                className="rounded-lg bg-[var(--danger)] px-4 py-2 text-sm font-semibold text-white hover:opacity-90 disabled:opacity-60"
              >
                {deleteBusy ? "Deleting…" : "Delete project"}
              </button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
