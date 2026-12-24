"use client";

import { useRef, useState, type KeyboardEvent } from "react";
import { Icon } from "@/components/icons";

const styles = [
  { id: "study", title: "Study notes", category: "Learning", description: "Turn dense material into something you can actually remember.", color: "sage", icon: "book", heading: "The science of\nremembering.", subtitle: "A closer look at how we learn", section: "Make the ideas stick", body: "Learning becomes more meaningful when we connect new information to what we already know. Structure gives those connections a place to grow.", note: "Recall is a skill. Give yourself time to practise it." },
  { id: "technical", title: "Technical documentation", category: "Work", description: "Explain complex systems with structure and calm.", color: "iris", icon: "code", heading: "Built to be\nunderstood.", subtitle: "A guide to your next system", section: "Start with the architecture", body: "Good documentation makes decisions visible. Explain how the pieces fit together, why they exist, and what someone needs to get started.", note: "Clarity is part of the implementation." },
  { id: "report", title: "Professional report", category: "Work", description: "Present findings with evidence and a clear point of view.", color: "sand", icon: "report", heading: "A wider\nperspective.", subtitle: "Ideas, evidence and next steps", section: "The story behind the findings", body: "A useful report connects evidence with a clear point of view. Lead with the findings, explain the context, and make the next steps easy to understand.", note: "Make the evidence as clear as the recommendation." },
  { id: "guide", title: "Educational guide", category: "Learning", description: "Walk someone through an idea, one step at a time.", color: "blue", icon: "layers", heading: "One idea.\nA new beginning.", subtitle: "A practical path to understanding", section: "Build from the familiar", body: "A thoughtful guide meets the reader where they are. Introduce one concept at a time, make room for examples, and connect each step to the next.", note: "The best starting point is something you already know." },
] as const;

type Style = (typeof styles)[number];
type Filter = "All styles" | "Learning" | "Work";

function MiniDocument({ item }: { item: Style }) {
  return (
    <div className={`mini-document mini-${item.id}`} aria-hidden="true">
      <div className="mini-doc-header">
        <span>DocuMind / {item.category}</span>
        <span>01</span>
      </div>
      <div className="mini-doc-title">
        {item.heading.split("\n").map((line) => (
          <span key={line}>{line}</span>
        ))}
      </div>
      <div className="mini-doc-subtitle">{item.subtitle}</div>
      {item.id === "technical" ? (
        <div className="mini-code">
          <span><i>const</i> clarity = {"{"}</span>
          <span>&nbsp;&nbsp;ideas: <b>connected</b>,</span>
          <span>&nbsp;&nbsp;context: <b>kept</b></span>
          <span>{"}"}</span>
        </div>
      ) : item.id === "report" ? (
        <div className="mini-bars"><span /><span /><span /><span /><span /><span /></div>
      ) : item.id === "guide" ? (
        <div className="mini-steps"><span>Explore</span><i /><span>Connect</span><i /><span>Apply</span></div>
      ) : (
        <div className="mini-callout"><span>One thing to remember</span><i /><i /></div>
      )}
      <div className="mini-text-lines"><i /><i /><i /></div>
      <div className="mini-doc-bottom"><span>{item.category} collection</span><span>1</span></div>
    </div>
  );
}

export function DocumentLibrary() {
  const [filter, setFilter] = useState<Filter>("All styles");
  const [selected, setSelected] = useState<Style | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const visible = styles.filter((item) => filter === "All styles" || item.category === filter);

  function preview(item: Style) {
    setSelected(item);
    dialog.current?.showModal();
  }

  function containFocus(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.key !== "Tab") return;
    const buttons = event.currentTarget.querySelectorAll<HTMLButtonElement>("button");
    const first = buttons[0];
    const last = buttons[buttons.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }

  return (
    <section id="document-library" className="document-library" aria-labelledby="library-title">
      <div className="section-heading">
        <div>
          <p className="section-kicker">Document styles</p>
          <h2 id="library-title">Find your starting point</h2>
          <p>Four formats, each designed for a different kind of thinking.</p>
        </div>
        <span className="sample-label"><Icon name="spark" size={14} />Sample previews</span>
      </div>

      <div className="library-toolbar">
        <div className="filter-group" aria-label="Filter document styles">
          {(["All styles", "Learning", "Work"] as const).map((value) => (
            <button key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>
              {value}
              {value === "All styles" && <span className="filter-count">4</span>}
            </button>
          ))}
        </div>
        <p className="preview-hint">
          <Icon name="file" size={13} />
          Click a card to preview
        </p>
      </div>

      <div className="template-grid">
        {visible.map((item) => (
          <button
            className={`template-card theme-${item.color}`}
            key={item.id}
            onClick={() => preview(item)}
            aria-label={`Preview ${item.title}`}
          >
            <div className="template-art">
              <MiniDocument item={item} />
              <span className="template-hover-action">
                View preview
                <Icon name="arrow-up" size={13} />
              </span>
            </div>
            <div className="template-meta">
              <span className="template-icon"><Icon name={item.icon} size={17} /></span>
              <div className="template-meta-copy">
                <h3>{item.title}</h3>
                <p>{item.description}</p>
              </div>
              <Icon name="arrow-up" size={15} className="template-arrow" />
            </div>
          </button>
        ))}
      </div>

      <p className="library-disclosure">
        <span className="disclosure-dot" />
        Design samples only. Document creation arrives in a later phase.
      </p>

      <dialog
        ref={dialog}
        className="preview-dialog"
        aria-labelledby="preview-title"
        aria-describedby="preview-description"
        onClose={() => setSelected(null)}
        onKeyDown={containFocus}
      >
        <div className="preview-dialog-header">
          <div>
            <span className="preview-eyebrow">Document style</span>
            <h2 id="preview-title">{selected?.title ?? "Document preview"}</h2>
          </div>
          <button className="icon-button" aria-label="Close preview" onClick={() => dialog.current?.close()} autoFocus>
            <Icon name="close" size={20} />
          </button>
        </div>

        <div className={`preview-dialog-body theme-${selected?.color ?? "sage"}`}>
          <article className="sample-document">
            <div className="sample-doc-brand">
              <Icon name="file" size={16} />
              <span>DocuMind</span>
              <span className="sample-doc-brand-tag">Sample document</span>
            </div>
            <h3>{selected?.heading.replace("\n", " ")}</h3>
            <p className="sample-doc-subtitle">{selected?.subtitle}</p>
            <hr />
            <h4>{selected?.section}</h4>
            <p>{selected?.body}</p>
            <blockquote>{selected?.note}</blockquote>
            <h4>A useful starting point</h4>
            <ul>
              <li>Introduce the key ideas with a clear structure.</li>
              <li>Add context, examples and supporting details.</li>
              <li>Give the reader something to take away.</li>
            </ul>
            <footer><span>DocuMind style preview</span><span>1</span></footer>
          </article>
        </div>

        <div className="preview-dialog-footer">
          <p id="preview-description">This is a static design sample. Creation and editing arrive in later phases.</p>
          <button className="secondary-button" onClick={() => dialog.current?.close()}>
            Back to workspace
            <Icon name="arrow" size={15} />
          </button>
        </div>
      </dialog>
    </section>
  );
}
