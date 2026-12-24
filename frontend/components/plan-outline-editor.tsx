"use client";

import { useState } from "react";
import { apiFetch } from "@/lib/api";

export interface EditablePlanSection {
  section_id: string;
  title: string;
  description?: string;
  required?: boolean;
  required_content?: string[];
  expected_content_types?: string[];
  source_references?: unknown[];
}

interface PlanOutlineEditorProps {
  projectId: string;
  planId: string;
  initialSections: EditablePlanSection[];
  onSaved: (sections: EditablePlanSection[]) => void;
}

function makeSectionId(title: string, existing: Set<string>): string {
  const base =
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .replace(/^[^a-z]+/, "")
      .slice(0, 48) || "section";
  let candidate = base.length < 2 ? `sec_${base}` : base;
  let n = 2;
  while (existing.has(candidate)) {
    candidate = `${base.slice(0, 40)}_${n}`;
    n += 1;
  }
  return candidate;
}

export function PlanOutlineEditor({
  projectId,
  planId,
  initialSections,
  onSaved,
}: PlanOutlineEditorProps) {
  const [sections, setSections] = useState<EditablePlanSection[]>(() =>
    initialSections.map((s) => ({
      ...s,
      description: s.description ?? "",
      required: s.required ?? true,
    })),
  );
  const [newTitle, setNewTitle] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const move = (index: number, delta: number) => {
    const nextIdx = index + delta;
    if (nextIdx < 0 || nextIdx >= sections.length) return;
    const copy = [...sections];
    const [item] = copy.splice(index, 1);
    copy.splice(nextIdx, 0, item);
    setSections(copy);
    setNotice(null);
  };

  const update = (index: number, patch: Partial<EditablePlanSection>) => {
    setSections((prev) => prev.map((s, i) => (i === index ? { ...s, ...patch } : s)));
    setNotice(null);
  };

  const remove = (index: number) => {
    setSections((prev) => prev.filter((_, i) => i !== index));
    setNotice(null);
  };

  const addSection = () => {
    const trimmed = newTitle.trim();
    if (!trimmed) return;
    const existing = new Set(sections.map((s) => s.section_id));
    setSections((prev) => [
      ...prev,
      {
        section_id: makeSectionId(trimmed, existing),
        title: trimmed,
        description: `Cover ${trimmed} using grounded project sources.`,
        required: false,
      },
    ]);
    setNewTitle("");
    setNotice(null);
  };

  const saveOutline = async () => {
    if (sections.length === 0) {
      setError("Keep at least one section in the outline.");
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    const res = await apiFetch<{ sections?: EditablePlanSection[] }>(
      `/api/v1/projects/${projectId}/plans/${planId}/sections`,
      {
        method: "PATCH",
        body: JSON.stringify({
          sections: sections.map((s) => ({
            section_id: s.section_id,
            title: s.title.trim(),
            description: (s.description ?? "").trim() || s.title.trim(),
            required: Boolean(s.required),
            required_content: s.required_content ?? [],
            expected_content_types: s.expected_content_types ?? [],
            source_references: s.source_references ?? [],
          })),
        }),
      },
    );
    setSaving(false);
    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    setNotice("Outline saved.");
    onSaved(res.data.sections ?? sections);
  };

  return (
    <div className="border-t border-[var(--line-light)] bg-[var(--paper)] px-4 py-3.5">
      <div className="mb-2 flex items-center justify-between gap-2">
        <p className="text-xs font-semibold text-[var(--ink)]">
          Outline ({sections.length} sections)
        </p>
        <button
          type="button"
          onClick={() => void saveOutline()}
          disabled={saving}
          className="rounded-md bg-[var(--accent)] px-3 py-1 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
        >
          {saving ? "Saving…" : "Save outline"}
        </button>
      </div>

      {error && (
        <p role="alert" className="mb-2 text-xs text-[var(--danger)]">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="mb-2 text-xs font-medium text-[var(--accent)]">
          {notice}
        </p>
      )}

      <ul className="space-y-2">
        {sections.map((sec, idx) => (
          <li
            key={sec.section_id}
            className="rounded-lg border border-[var(--line)] bg-[var(--white)] p-2.5"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono-tech text-[11px] text-[var(--ink-soft)]">
                {String(idx + 1).padStart(2, "0")}
              </span>
              <input
                type="text"
                value={sec.title}
                onChange={(e) => update(idx, { title: e.target.value })}
                aria-label={`Section ${idx + 1} title`}
                className="min-w-[160px] flex-1 rounded-md border border-[var(--line)] px-2.5 py-1 text-xs font-medium text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              />
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--ink-muted)]">
                <input
                  type="checkbox"
                  checked={Boolean(sec.required)}
                  onChange={(e) => update(idx, { required: e.target.checked })}
                />
                Required
              </label>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => move(idx, -1)}
                  disabled={idx === 0}
                  aria-label={`Move ${sec.title} up`}
                  className="rounded border border-[var(--line)] px-1.5 py-0.5 text-[11px] text-[var(--ink-muted)] hover:bg-[var(--paper-warm)] disabled:opacity-40"
                >
                  ↑
                </button>
                <button
                  type="button"
                  onClick={() => move(idx, 1)}
                  disabled={idx === sections.length - 1}
                  aria-label={`Move ${sec.title} down`}
                  className="rounded border border-[var(--line)] px-1.5 py-0.5 text-[11px] text-[var(--ink-muted)] hover:bg-[var(--paper-warm)] disabled:opacity-40"
                >
                  ↓
                </button>
                <button
                  type="button"
                  onClick={() => remove(idx)}
                  aria-label={`Remove ${sec.title}`}
                  className="rounded border border-[#E7C7C2] px-1.5 py-0.5 text-[11px] text-[var(--danger)] hover:bg-[var(--danger-bg)]"
                >
                  Remove
                </button>
              </div>
            </div>
            <input
              type="text"
              value={sec.description ?? ""}
              onChange={(e) => update(idx, { description: e.target.value })}
              placeholder="Section description or focus instructions"
              aria-label={`Section ${idx + 1} description`}
              className="mt-1.5 w-full rounded-md border border-[var(--line-light)] px-2.5 py-1 text-[11px] text-[var(--ink-muted)] focus:border-[var(--accent)] focus:outline-none"
            />
          </li>
        ))}
      </ul>

      <div className="mt-2.5 flex flex-wrap gap-2">
        <input
          type="text"
          value={newTitle}
          onChange={(e) => setNewTitle(e.target.value)}
          placeholder="New section title…"
          aria-label="New section title"
          className="min-w-[180px] flex-1 rounded-md border border-[var(--line)] bg-[var(--white)] px-2.5 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
        />
        <button
          type="button"
          onClick={addSection}
          disabled={!newTitle.trim()}
          className="rounded-md border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)] disabled:opacity-50"
        >
          + Add section
        </button>
      </div>
    </div>
  );
}
