"use client";

import { useState } from "react";
import type { DocumentCreationSpec } from "@/lib/api";

export type DetailLevel = "brief" | "standard" | "detailed" | "comprehensive";
export type AudiencePreset =
  | "beginner"
  | "student"
  | "technical_professional"
  | "business_professional"
  | "executive"
  | "researcher"
  | "custom";
export type WritingStyle =
  | "formal"
  | "professional"
  | "conversational"
  | "academic"
  | "instructional";
export type ReadingLevel = "simple" | "standard" | "advanced";
export type StructureMode = "auto" | "template" | "custom";
export type ContentRequirement =
  | "simple_explanations"
  | "technical_explanations"
  | "practical_examples"
  | "step_by_step_instructions"
  | "tables"
  | "comparisons"
  | "key_takeaways"
  | "important_definitions"
  | "checklists"
  | "faqs"
  | "exercises_and_questions"
  | "recommendations_and_actions";

export interface DocumentCustomizationState {
  detail_level: DetailLevel;
  purpose: string;
  audience_preset: AudiencePreset | "";
  writing_style: WritingStyle;
  reading_level: ReadingLevel;
  structure_mode: StructureMode;
  terminology_preferences: string;
  additional_instructions: string;
  content_requirements: ContentRequirement[];
}

export const DEFAULT_CUSTOMIZATION: DocumentCustomizationState = {
  detail_level: "standard",
  purpose: "",
  audience_preset: "",
  writing_style: "professional",
  reading_level: "standard",
  structure_mode: "auto",
  terminology_preferences: "",
  additional_instructions: "",
  content_requirements: [],
};

const DETAIL_OPTIONS: { value: DetailLevel; label: string; hint: string }[] = [
  { value: "brief", label: "Brief", hint: "Concise summary & key points" },
  { value: "standard", label: "Standard", hint: "Balanced prose & evidence" },
  { value: "detailed", label: "Detailed", hint: "Thorough coverage & examples" },
  { value: "comprehensive", label: "Comprehensive", hint: "In-depth guide & full citations" },
];

const AUDIENCE_OPTIONS: { value: AudiencePreset; label: string }[] = [
  { value: "beginner", label: "Beginner" },
  { value: "student", label: "Student" },
  { value: "technical_professional", label: "Technical professional" },
  { value: "business_professional", label: "Business professional" },
  { value: "executive", label: "Executive" },
  { value: "researcher", label: "Researcher" },
  { value: "custom", label: "Custom" },
];

const STYLE_OPTIONS: { value: WritingStyle; label: string }[] = [
  { value: "professional", label: "Professional" },
  { value: "formal", label: "Formal" },
  { value: "conversational", label: "Conversational" },
  { value: "academic", label: "Academic" },
  { value: "instructional", label: "Instructional" },
];

const READING_LEVEL_OPTIONS: { value: ReadingLevel; label: string }[] = [
  { value: "simple", label: "Simple" },
  { value: "standard", label: "Standard" },
  { value: "advanced", label: "Advanced" },
];

const STRUCTURE_OPTIONS: { value: StructureMode; label: string }[] = [
  { value: "auto", label: "Automatic outline" },
  { value: "template", label: "Template structure" },
  { value: "custom", label: "Custom outline" },
];

const CONTENT_REQUIREMENT_OPTIONS: { value: ContentRequirement; label: string }[] = [
  { value: "simple_explanations", label: "Simple explanations" },
  { value: "technical_explanations", label: "Technical explanations" },
  { value: "practical_examples", label: "Practical examples" },
  { value: "step_by_step_instructions", label: "Step-by-step instructions" },
  { value: "tables", label: "Tables" },
  { value: "comparisons", label: "Comparisons" },
  { value: "key_takeaways", label: "Key takeaways" },
  { value: "important_definitions", label: "Important definitions" },
  { value: "checklists", label: "Checklists" },
  { value: "faqs", label: "FAQs" },
  { value: "exercises_and_questions", label: "Exercises & questions" },
  { value: "recommendations_and_actions", label: "Recommendations & actions" },
];

export function buildCreationSpecPayload(state: DocumentCustomizationState): DocumentCreationSpec {
  return {
    purpose: state.purpose.trim() || null,
    audience_preset: state.audience_preset || null,
    content_requirements: state.content_requirements,
    writing_style: state.writing_style,
    reading_level: state.reading_level,
    terminology_preferences: state.terminology_preferences.trim() || null,
    additional_instructions: state.additional_instructions.trim() || null,
    structure_mode: state.structure_mode,
  };
}

interface CustomizeDocumentPanelProps {
  value: DocumentCustomizationState;
  onChange: (next: DocumentCustomizationState) => void;
}

export function CustomizeDocumentPanel({ value, onChange }: CustomizeDocumentPanelProps) {
  const [open, setOpen] = useState(false);

  const toggleRequirement = (req: ContentRequirement) => {
    const exists = value.content_requirements.includes(req);
    onChange({
      ...value,
      content_requirements: exists
        ? value.content_requirements.filter((r) => r !== req)
        : [...value.content_requirements, req],
    });
  };

  const activeCount =
    (value.detail_level !== "standard" ? 1 : 0) +
    (value.purpose.trim() ? 1 : 0) +
    (value.audience_preset ? 1 : 0) +
    (value.writing_style !== "professional" ? 1 : 0) +
    (value.reading_level !== "standard" ? 1 : 0) +
    (value.structure_mode !== "auto" ? 1 : 0) +
    (value.terminology_preferences.trim() ? 1 : 0) +
    (value.additional_instructions.trim() ? 1 : 0) +
    value.content_requirements.length;

  return (
    <div className="mt-4 rounded-xl border border-[var(--line)] bg-[var(--paper)]">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          className="inline-flex items-center gap-2 text-xs font-semibold text-[var(--ink)] hover:text-[var(--accent)] focus:outline-none focus-visible:underline"
        >
          <span>{open ? "▾" : "▸"} Customize document</span>
          {activeCount > 0 && (
            <span className="rounded-full border border-[var(--accent-line)] bg-[var(--accent-pale)] px-2 py-0.5 text-[10px] font-medium text-[var(--accent)]">
              {activeCount} customized
            </span>
          )}
        </button>
        {activeCount > 0 && (
          <button
            type="button"
            onClick={() => onChange(DEFAULT_CUSTOMIZATION)}
            className="text-xs font-medium text-[var(--ink-muted)] hover:text-[var(--danger)]"
          >
            Reset defaults
          </button>
        )}
      </div>

      {open && (
        <div className="space-y-4 border-t border-[var(--line-light)] px-4 py-4">
          {/* Depth level */}
          <div>
            <p className="mb-1.5 text-xs font-semibold text-[var(--ink)]">Depth</p>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {DETAIL_OPTIONS.map((opt) => {
                const active = value.detail_level === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={active}
                    onClick={() => onChange({ ...value, detail_level: opt.value })}
                    className={`rounded-lg border px-3 py-2 text-left transition ${
                      active
                        ? "border-[var(--accent-line)] bg-[var(--accent-pale)] text-[var(--accent)]"
                        : "border-[var(--line)] bg-[var(--white)] text-[var(--ink)] hover:bg-[var(--paper-warm)]"
                    }`}
                  >
                    <p className="text-xs font-semibold">{opt.label}</p>
                    <p className="mt-0.5 text-[11px] text-[var(--ink-soft)]">{opt.hint}</p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Audience, Style, Reading level, Structure */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-[var(--ink-soft)]">Audience</span>
              <select
                value={value.audience_preset}
                onChange={(e) =>
                  onChange({ ...value, audience_preset: e.target.value as AudiencePreset | "" })
                }
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-2.5 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              >
                <option value="">Auto-detect</option>
                {AUDIENCE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="mb-1 block text-xs font-medium text-[var(--ink-soft)]">
                Writing style
              </span>
              <select
                value={value.writing_style}
                onChange={(e) =>
                  onChange({ ...value, writing_style: e.target.value as WritingStyle })
                }
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-2.5 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              >
                {STYLE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="mb-1 block text-xs font-medium text-[var(--ink-soft)]">
                Reading level
              </span>
              <select
                value={value.reading_level}
                onChange={(e) =>
                  onChange({ ...value, reading_level: e.target.value as ReadingLevel })
                }
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-2.5 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              >
                {READING_LEVEL_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="mb-1 block text-xs font-medium text-[var(--ink-soft)]">
                Structure mode
              </span>
              <select
                value={value.structure_mode}
                onChange={(e) =>
                  onChange({ ...value, structure_mode: e.target.value as StructureMode })
                }
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-2.5 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              >
                {STRUCTURE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {/* Content requirements */}
          <div>
            <p className="mb-1.5 text-xs font-semibold text-[var(--ink)]">Content requirements</p>
            <div className="flex flex-wrap gap-1.5">
              {CONTENT_REQUIREMENT_OPTIONS.map((opt) => {
                const checked = value.content_requirements.includes(opt.value);
                return (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={checked}
                    onClick={() => toggleRequirement(opt.value)}
                    className={`rounded-full border px-2.5 py-1 text-xs transition ${
                      checked
                        ? "border-[var(--accent-line)] bg-[var(--accent-pale)] font-medium text-[var(--accent)]"
                        : "border-[var(--line)] bg-[var(--white)] text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Purpose & Terminology */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-[var(--ink-soft)]">
                Purpose (optional)
              </span>
              <input
                type="text"
                maxLength={500}
                value={value.purpose}
                onChange={(e) => onChange({ ...value, purpose: e.target.value })}
                placeholder="e.g. Onboard new team members or prepare a decision memo"
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              />
            </label>

            <label className="block">
              <span className="mb-1 block text-xs font-medium text-[var(--ink-soft)]">
                Terminology preferences (optional)
              </span>
              <input
                type="text"
                maxLength={500}
                value={value.terminology_preferences}
                onChange={(e) => onChange({ ...value, terminology_preferences: e.target.value })}
                placeholder="e.g. Define acronyms on first use; avoid internal jargon"
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
              />
            </label>
          </div>

          {/* Additional instructions */}
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-[var(--ink-soft)]">
              Additional instructions (optional)
            </span>
            <textarea
              rows={2}
              maxLength={2000}
              value={value.additional_instructions}
              onChange={(e) => onChange({ ...value, additional_instructions: e.target.value })}
              placeholder="Any specific focus, exclusions, or formatting preferences…"
              className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
            />
          </label>
        </div>
      )}
    </div>
  );
}
