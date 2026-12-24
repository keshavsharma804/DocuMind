"use client";

import { useCallback, useEffect, useState } from "react";
import { EditorContent, type JSONContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import Link from "@tiptap/extension-link";
import Strike from "@tiptap/extension-strike";
import { Table, TableRow, TableHeader, TableCell } from "@tiptap/extension-table";

export type ContentOrigin =
  | "ai_generated"
  | "user_edited"
  | "source_derived"
  | "accepted_proposal";

export interface DocumentSectionItem {
  document_id: string;
  document_version: number;
  section_id: string;
  order_index: number;
  title: string;
  content_origin: ContentOrigin;
  text: string;
  rich_content?: JSONContent | null;
  citation_ids: string[];
}

interface SectionEditorProps {
  projectId: string;
  documentId: string;
  documentVersion: number;
  section: DocumentSectionItem;
  onSaved?: (next: {
    documentId: string;
    version: number;
    section: DocumentSectionItem;
  }) => void;
}

const ORIGIN_LABEL: Record<ContentOrigin, { label: string; tone: string }> = {
  ai_generated: { label: "AI generated", tone: "bg-[#EBF0F3] text-[#3E5366] border-[#D4DFE6]" },
  user_edited: { label: "Edited by user", tone: "bg-[#EEF5F1] text-[#2F6248] border-[#C9DEC9]" },
  accepted_proposal: {
    label: "Accepted proposal",
    tone: "bg-[#F3EEE8] text-[#6E533E] border-[#E0D3C4]",
  },
  source_derived: { label: "Source derived", tone: "bg-[#ECEAEF] text-[#565066] border-[#DAD6E0]" },
};

function initialDoc(section: DocumentSectionItem): JSONContent {
  if (section.rich_content && section.rich_content.type === "doc") {
    return section.rich_content;
  }
  const paragraphs = section.text
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);
  if (paragraphs.length === 0) {
    return { type: "doc", content: [{ type: "paragraph" }] };
  }
  return {
    type: "doc",
    content: paragraphs.map((p) => ({
      type: "paragraph",
      content: [{ type: "text", text: p }],
    })),
  };
}

/** URL schemes that are safe to render as clickable links. */
const SAFE_URL_SCHEMES = new Set(["http", "https", "mailto"]);

function isSafeUrl(url: string): boolean {
  try {
    const parsed = new URL(url.trim());
    return SAFE_URL_SCHEMES.has(parsed.protocol.replace(":", "").toLowerCase());
  } catch {
    return false;
  }
}

/** Keep only schema-supported Tiptap nodes & marks so editor output matches backend validation. */
function sanitizeForBackend(doc: JSONContent): JSONContent {
  const allowedMarks = new Set(["bold", "italic", "code", "link", "strike"]);
  const allowedNodes = new Set([
    "paragraph",
    "heading",
    "bulletList",
    "orderedList",
    "listItem",
    "codeBlock",
    "blockquote",
    "table",
    "tableRow",
    "tableHeader",
    "tableCell",
  ]);

  const cleanMarks = (
    marks: JSONContent[] | undefined,
  ): { type: string; attrs?: { href?: string } }[] => {
    if (!marks) return [];
    const out: { type: string; attrs?: { href?: string } }[] = [];
    const seen = new Set<string>();
    for (const m of marks) {
      if (!m || typeof m.type !== "string") continue;
      if (!allowedMarks.has(m.type)) continue;
      if (seen.has(m.type)) continue;
      seen.add(m.type);
      const entry: { type: string; attrs?: { href?: string } } = { type: m.type };
      if (m.type === "link" && typeof m.attrs === "object" && m.attrs !== null) {
        const href = String((m.attrs as { href?: string }).href ?? "").trim();
        if (href && isSafeUrl(href)) {
          entry.attrs = { href };
        }
      }
      out.push(entry);
    }
    return out;
  };

  const cleanInline = (nodes: JSONContent[] | undefined): JSONContent[] => {
    if (!nodes) return [];
    const out: JSONContent[] = [];
    for (const node of nodes) {
      if (node.type === "hardBreak") {
        out.push({ type: "hardBreak" });
      } else if (node.type === "text" && typeof node.text === "string") {
        const marks = cleanMarks(node.marks);
        const entry: JSONContent = { type: "text", text: node.text };
        if (marks.length > 0) {
          entry.marks = marks as JSONContent["marks"];
        }
        out.push(entry);
      }
    }
    return out;
  };

  const cleanListItems = (items: JSONContent[] | undefined): JSONContent[] => {
    if (!items) return [];
    const out: JSONContent[] = [];
    for (const item of items) {
      if (item.type !== "listItem") continue;
      const paras: JSONContent[] = (item.content ?? [])
        .filter((c) => c.type === "paragraph" || c.type === "bulletList" || c.type === "orderedList")
        .map((c) => {
          if (c.type === "paragraph") {
            const inline = cleanInline(c.content);
            return inline.length > 0 ? { type: "paragraph", content: inline } : { type: "paragraph" };
          }
          // Nested list inside a list item
          const cleaned = cleanBlockNode(c);
          return cleaned ? cleaned : { type: "paragraph" };
        });
      out.push({
        type: "listItem",
        content: paras.length > 0 ? paras : [{ type: "paragraph" }],
      });
    }
    return out;
  };

  const cleanBlockNode = (node: JSONContent): JSONContent | null => {
    if (!allowedNodes.has(node.type ?? "")) return null;
    if (node.type === "paragraph") {
      const inline = cleanInline(node.content);
      return inline.length > 0 ? { type: "paragraph", content: inline } : { type: "paragraph" };
    }
    if (node.type === "heading") {
      const rawLevel = Number(node.attrs?.level ?? 2);
      const level = Math.max(1, Math.min(6, Number.isFinite(rawLevel) ? rawLevel : 2));
      const inline = cleanInline(node.content);
      return inline.length > 0
        ? { type: "heading", attrs: { level }, content: inline }
        : { type: "heading", attrs: { level } };
    }
    if (node.type === "bulletList") {
      const items = cleanListItems(node.content);
      return items.length > 0 ? { type: "bulletList", content: items } : null;
    }
    if (node.type === "orderedList") {
      const items = cleanListItems(node.content);
      if (items.length > 0) {
        const rawStart = Number(node.attrs?.start ?? 1);
        const start = Number.isFinite(rawStart) && rawStart >= 1 ? Math.floor(rawStart) : 1;
        return start > 1
          ? { type: "orderedList", attrs: { start }, content: items }
          : { type: "orderedList", content: items };
      }
      return null;
    }
    if (node.type === "codeBlock") {
      const inline = cleanInline(node.content);
      const lang =
        typeof node.attrs?.language === "string" && node.attrs.language.trim()
          ? node.attrs.language.trim().slice(0, 30)
          : null;
      const entry: JSONContent = { type: "codeBlock" };
      if (lang) entry.attrs = { language: lang };
      if (inline.length > 0) entry.content = inline;
      return entry;
    }
    if (node.type === "blockquote") {
      const paras = (node.content ?? [])
        .filter((c) => c.type === "paragraph")
        .map((p) => {
          const inline = cleanInline(p.content);
          return inline.length > 0 ? { type: "paragraph", content: inline } : { type: "paragraph" };
        });
      if (paras.length > 0) return { type: "blockquote", content: paras };
      return null;
    }
    if (node.type === "table") {
      const rows = (node.content ?? [])
        .filter((r) => r.type === "tableRow" || r.type === "tableHeader")
        .map((r) => {
          const cells = (r.content ?? [])
            .filter((c) => c.type === "tableCell")
            .map((c) => {
              const header = typeof c.attrs?.header === "boolean" ? c.attrs.header : false;
              const cellContent = (c.content ?? [])
                .filter(
                  (p) =>
                    p.type === "paragraph" ||
                    p.type === "bulletList" ||
                    p.type === "orderedList",
                )
                .map((p) => {
                  if (p.type === "paragraph") {
                    const inline = cleanInline(p.content);
                    return inline.length > 0
                      ? { type: "paragraph", content: inline }
                      : { type: "paragraph" };
                  }
                  // Nested list inside a table cell
                  return cleanBlockNode(p);
                })
                .filter(Boolean) as JSONContent[];
              return {
                type: "tableCell",
                ...(header ? { attrs: { header: true } } : {}),
                content: cellContent.length > 0 ? cellContent : [{ type: "paragraph" }],
              };
            });
          if (cells.length === 0) return null;
          return r.type === "tableHeader"
            ? { type: "tableHeader", content: cells }
            : { type: "tableRow", content: cells };
        })
        .filter(Boolean) as JSONContent[];
      return rows.length > 0 ? { type: "table", content: rows } : null;
    }
    if (node.type === "tableRow" || node.type === "tableHeader" || node.type === "tableCell") {
      return null; // should only appear inside a table
    }
    return null;
  };

  const blocks: JSONContent[] = [];
  for (const node of doc.content ?? []) {
    const cleaned = cleanBlockNode(node);
    if (cleaned) blocks.push(cleaned);
  }

  return { type: "doc", content: blocks };
}

interface LinkDialogState {
  open: boolean;
  mode: "insert" | "edit";
  href: string;
  text: string;
}

export function SectionEditor({
  projectId,
  documentId,
  documentVersion,
  section,
  onSaved,
}: SectionEditorProps) {
  const [title, setTitle] = useState(section.title);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [origin, setOrigin] = useState<ContentOrigin>(section.content_origin);
  const [linkDialog, setLinkDialog] = useState<LinkDialogState>({
    open: false,
    mode: "insert",
    href: "",
    text: "",
  });

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        strike: false, // handled by the standalone Strike extension below
        horizontalRule: false,
      }),
      Link.configure({
        openOnClick: false,
        enableClickSelection: true,
        defaultProtocol: "https",
      }),
      Strike.configure({}),
      Table.configure({
        resizable: false,
      }),
      TableRow,
      TableHeader,
      TableCell,
    ],
    content: initialDoc(section),
    immediatelyRender: false,
    editorProps: {
      attributes: {
        class:
          "min-h-[180px] rounded-md border border-[var(--line)] bg-[var(--white)] px-4 py-3 text-[15px] leading-relaxed text-[var(--ink)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)] [&_ul]:list-disc [&_ul]:pl-6 [&_ol]:list-decimal [&_ol]:pl-6 [&_pre]:rounded [&_pre]:bg-[var(--paper-warm)] [&_pre]:p-3 [&_pre]:font-mono [&_pre]:text-xs [&_code]:rounded [&_code]:bg-[var(--paper-warm)] [&_code]:px-1 [&_code]:font-mono [&_code]:text-[0.9em] [&_blockquote]:border-l-2 [&_blockquote]:border-[var(--accent-line)] [&_blockquote]:pl-3 [&_p]:mb-2 [&_a]:text-[var(--accent)] [&_a]:underline [&_a]:hover:text-[var(--accent-hover)] [&_strike]:line-through",
        "aria-label": `Edit section ${section.title}`,
      },
    },
    onUpdate: () => {
      setDirty(true);
      setStatusMessage(null);
      setErrorMessage(null);
    },
  });

  useEffect(() => {
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!dirty) return;
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [dirty]);

  const handleSave = useCallback(async () => {
    if (!editor || saving) return;
    setSaving(true);
    setErrorMessage(null);
    setStatusMessage(null);

    const richContent = sanitizeForBackend(editor.getJSON());
    const csrfCookie = document.cookie
      .split("; ")
      .find((entry) => entry.startsWith("dm_csrf="))
      ?.split("=")[1];

    try {
      const response = await fetch(
        `/api/v1/projects/${projectId}/documents/${documentId}/sections/${section.section_id}`,
        {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            ...(csrfCookie ? { "X-CSRF-Token": decodeURIComponent(csrfCookie) } : {}),
          },
          body: JSON.stringify({
            expected_version: documentVersion,
            title: title.trim() || section.title,
            rich_content: richContent,
            change_summary: "Updated via rich section editor",
          }),
        },
      );

      if (response.status === 409) {
        setErrorMessage(
          "A newer version of this document already exists. Refresh before saving to avoid overwriting changes.",
        );
        return;
      }
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        setErrorMessage(payload?.error?.message ?? "Could not save section changes.");
        return;
      }

      const data = await response.json();
      setOrigin("user_edited");
      setDirty(false);
      setStatusMessage(`Saved as immutable version v${data.version}.`);
      onSaved?.({
        documentId: data.document_id,
        version: data.version,
        section: data.section,
      });
    } catch {
      setErrorMessage("Network error while saving section changes.");
    } finally {
      setSaving(false);
    }
  }, [
    documentId,
    documentVersion,
    editor,
    onSaved,
    projectId,
    saving,
    section.section_id,
    section.title,
    title,
  ]);

  const badge = ORIGIN_LABEL[origin];

  const isActive = (mark: string) => editor?.isActive(mark) ?? false;
  const isLinkActive = editor?.isActive("link") ?? false;
  const linkHref = editor?.getAttributes("link").href ?? "";

  const openLinkDialog = (mode: "insert" | "edit" = "insert") => {
    if (!editor) return;
    setLinkDialog({
      open: true,
      mode,
      href: mode === "edit" ? linkHref : "",
      text: mode === "edit" ? editor.getText() : "",
    });
  };

  const closeLinkDialog = () => setLinkDialog((prev) => ({ ...prev, open: false }));

  const submitLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editor) return;
    const href = linkDialog.href.trim();
    if (!href || !isSafeUrl(href)) {
      setErrorMessage("Please enter a valid http, https, or mailto URL.");
      return;
    }
    setErrorMessage(null);
    try {
      if (linkDialog.mode === "edit" && isLinkActive) {
        await editor.chain().focus().unsetLink().setLink({ href }).run();
      } else {
        await editor.chain().focus().setLink({ href }).run();
      }
      setDirty(true);
      closeLinkDialog();
    } catch {
      setErrorMessage("Could not apply link.");
    }
  };

  const removeLink = () => {
    if (!editor) return;
    editor.chain().focus().unsetLink().run();
    setDirty(true);
    closeLinkDialog();
  };

  const insertTable = () => {
    if (!editor) return;
    const rows = window.prompt("Number of rows:", "3");
    if (rows === null) return;
    const cols = window.prompt("Number of columns:", "3");
    if (cols === null) return;
    const r = Math.max(1, Math.min(50, parseInt(rows, 10) || 3));
    const c = Math.max(1, Math.min(20, parseInt(cols, 10) || 3));
    try {
      editor.chain().focus().insertTable({ rows: r, cols: c }).run();
      setDirty(true);
    } catch {
      setErrorMessage("Could not insert table.");
    }
  };

  return (
    <section
      aria-labelledby={`heading-${section.section_id}`}
      className="rounded-[var(--radius)] border border-[var(--line)] bg-[var(--white)] p-5 shadow-[var(--shadow)]"
    >
      <div className="mb-4 flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2.5">
          <input
            id={`heading-${section.section_id}`}
            type="text"
            value={title}
            onChange={(e) => {
              setTitle(e.target.value);
              setDirty(true);
            }}
            aria-label="Section title"
            className="min-w-[160px] flex-1 rounded-md border border-transparent bg-transparent px-1 py-0.5 text-lg font-semibold text-[var(--ink)] hover:border-[var(--line)] focus:border-[var(--accent)] focus:outline-none"
          />
          <span
            className={`inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${badge.tone}`}
          >
            {badge.label}
          </span>
        </div>

        <div className="flex shrink-0 items-center justify-end gap-2 text-xs">
          {dirty ? (
            <span className="font-medium text-[var(--warn)]" role="status">
              Unsaved changes
            </span>
          ) : (
            <span className="text-[var(--ink-soft)]">v{documentVersion}</span>
          )}
          <button
            type="button"
            onClick={handleSave}
            disabled={saving || !dirty}
            className="rounded-md bg-[var(--accent)] px-3.5 py-1.5 text-sm font-medium text-white transition hover:bg-[var(--accent-hover)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save section"}
          </button>
        </div>
      </div>

      <div
        role="toolbar"
        aria-label="Formatting controls"
        className="mb-2 flex flex-wrap items-center gap-1 border-b border-[var(--line-light)] pb-2"
      >
        <button
          type="button"
          onClick={() => editor?.chain().focus().toggleBold().run()}
          aria-pressed={isActive("bold")}
          aria-label="Bold"
          className={`rounded px-2.5 py-1 text-xs font-semibold ${
            isActive("bold")
              ? "bg-[var(--accent-pale)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
          }`}
        >
          B
        </button>
        <button
          type="button"
          onClick={() => editor?.chain().focus().toggleItalic().run()}
          aria-pressed={isActive("italic")}
          aria-label="Italic"
          className={`rounded px-2.5 py-1 text-xs italic ${
            isActive("italic")
              ? "bg-[var(--accent-pale)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
          }`}
        >
          I
        </button>
        <button
          type="button"
          onClick={() => editor?.chain().focus().toggleStrike().run()}
          aria-pressed={isActive("strike")}
          aria-label="Strikethrough"
          className={`rounded px-2.5 py-1 text-xs ${
            isActive("strike")
              ? "bg-[var(--accent-pale)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
          }`}
        >
          S̶
        </button>
        <button
          type="button"
          onClick={() => editor?.chain().focus().toggleCode().run()}
          aria-pressed={isActive("code")}
          aria-label="Inline code"
          className={`rounded px-2.5 py-1 font-mono text-xs ${
            isActive("code")
              ? "bg-[var(--accent-pale)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
          }`}
        >
          {"`code`"}
        </button>
        <button
          type="button"
          onClick={() => openLinkDialog("insert")}
          aria-pressed={isLinkActive}
          aria-label={isLinkActive ? "Edit link" : "Insert link"}
          className={`rounded px-2.5 py-1 text-xs ${
            isLinkActive
              ? "bg-[var(--accent-pale)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
          }`}
        >
          <span aria-hidden="true">🔗</span>
          <span className="sr-only">{isLinkActive ? "Edit link" : "Insert link"}</span>
        </button>
        <button
          type="button"
          onClick={() => editor?.chain().focus().toggleBulletList().run()}
          aria-pressed={isActive("bulletList")}
          aria-label="Bullet list"
          className={`rounded px-2.5 py-1 text-xs ${
            isActive("bulletList")
              ? "bg-[var(--accent-pale)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
          }`}
        >
          List
        </button>
        <button
          type="button"
          onClick={() => editor?.chain().focus().toggleOrderedList().run()}
          aria-pressed={isActive("orderedList")}
          aria-label="Numbered list"
          className={`rounded px-2.5 py-1 text-xs ${
            isActive("orderedList")
              ? "bg-[var(--accent-pale)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
          }`}
        >
          1. List
        </button>
        <button
          type="button"
          onClick={insertTable}
          aria-label="Insert table"
          className="rounded px-2.5 py-1 text-xs text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
        >
          <span aria-hidden="true">📊</span>
          <span className="sr-only">Insert table</span>
        </button>
        <button
          type="button"
          onClick={() => editor?.chain().focus().toggleCodeBlock().run()}
          aria-pressed={isActive("codeBlock")}
          aria-label="Code block"
          className={`rounded px-2.5 py-1 font-mono text-xs ${
            isActive("codeBlock")
              ? "bg-[var(--accent-pale)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
          }`}
        >
          {"</>"}
        </button>
      </div>

      {linkDialog.open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label={linkDialog.mode === "insert" ? "Insert link" : "Edit link"}
        >
          <button
            type="button"
            aria-label="Close dialog"
            onClick={closeLinkDialog}
            className="fixed inset-0 bg-[#1F211D]/30 backdrop-blur-[2px]"
          />
          <form
            onSubmit={submitLink}
            className="relative z-10 w-full max-w-md rounded-2xl border border-[var(--line)] bg-[var(--white)] p-6 shadow-[var(--shadow-modal)]"
          >
            <h2 className="text-lg font-semibold text-[var(--ink)]">
              {linkDialog.mode === "insert" ? "Insert link" : "Edit link"}
            </h2>
            <p className="mt-1 text-sm text-[var(--ink-muted)]">
              Enter a web address (http, https, or mailto).
            </p>
            {errorMessage ? (
              <p role="alert" className="mt-3 rounded-lg bg-[var(--danger-bg)] px-3 py-2 text-xs text-[var(--danger)]">
                {errorMessage}
              </p>
            ) : null}
            <div className="mt-4 space-y-3.5">
              <div>
                <label htmlFor="link-url" className="mb-1 block text-sm font-medium text-[var(--ink)]">
                  URL
                </label>
                <input
                  id="link-url"
                  type="text"
                  value={linkDialog.href}
                  onChange={(e) => setLinkDialog((prev) => ({ ...prev, href: e.target.value }))}
                  placeholder="https://example.com/page"
                  aria-label="Link URL"
                  className="w-full rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
                />
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={closeLinkDialog}
                className="rounded-lg border border-[var(--line)] px-3.5 py-2 text-sm font-medium text-[var(--ink-muted)] hover:bg-[var(--paper-warm)]"
              >
                Cancel
              </button>
              {isLinkActive && linkDialog.mode === "edit" && (
                <button
                  type="button"
                  onClick={removeLink}
                  className="rounded-lg border border-[#E7C7C2] px-3.5 py-2 text-sm font-medium text-[var(--danger)] hover:bg-[var(--danger-bg)]"
                >
                  Remove link
                </button>
              )}
              <button
                type="submit"
                disabled={!linkDialog.href.trim() || !isSafeUrl(linkDialog.href.trim())}
                className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
              >
                {linkDialog.mode === "edit" ? "Save link" : "Insert link"}
              </button>
            </div>
          </form>
        </div>
      )}

      <EditorContent editor={editor} />

      {section.citation_ids.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-[var(--ink-muted)]">
          <span className="font-medium">Preserved citations:</span>
          {section.citation_ids.map((cid) => (
            <code
              key={cid}
              className="rounded bg-[var(--paper-warm)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--ink)]"
            >
              {cid}
            </code>
          ))}
        </div>
      )}

      {statusMessage && (
        <p role="status" className="mt-3 text-sm font-medium text-[var(--good)]">
          {statusMessage}
        </p>
      )}
      {errorMessage && (
        <p role="alert" className="mt-3 text-sm font-medium text-[var(--danger)]">
          {errorMessage}
        </p>
      )}
    </section>
  );
}
