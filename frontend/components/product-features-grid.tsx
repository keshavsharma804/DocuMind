"use client";

import { useEffect, useState } from "react";
import { IconName, UiIcon } from "@/components/ui-icons";

/* ---- Live animated mini-visuals with relatable, everyday examples ---- */

function AnimSources() {
  const [tick, setTick] = useState(0);
  const sources = [
    "Research.pdf",
    "Budget.xlsx",
    "Meeting Notes.docx",
    "Slides.pptx",
    "Webpage",
    "Video",
    "Images",
  ];

  useEffect(() => {
    const id = window.setInterval(() => setTick((t) => (t + 1) % (sources.length + 2)), 680);
    return () => clearInterval(id);
  }, [sources.length]);

  return (
    <div className="flex h-full flex-col justify-center gap-3 p-5">
      <div className="flex flex-wrap gap-1.5">
        {sources.map((s, i) => {
          const active = i < tick;
          return (
            <span
              key={s}
              className={`rounded-full px-3 py-1 text-[11.5px] font-medium transition-all duration-300 ${
                active
                  ? "scale-100 bg-[#141414] text-[#FFFFFF]"
                  : "scale-95 bg-[#FFFFFF] text-[#737373]"
              }`}
            >
              {active ? `✓ ${s}` : s}
            </span>
          );
        })}
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#E5E5E5]">
        <div
          className="h-full rounded-full bg-[#0E7047] transition-all duration-500"
          style={{ width: `${Math.min(100, (tick / sources.length) * 100)}%` }}
        />
      </div>
    </div>
  );
}

function AnimSearch() {
  const queries = [
    "What is the approved launch date?",
    "What is the Q3 budget limit?",
    "Main takeaway from the survey?",
  ];
  const answers = [
    "April 2 · Meeting Notes p.3",
    "$48,000 · Budget.xlsx",
    "Faster onboarding · Research.pdf",
  ];
  const [idx, setIdx] = useState(0);

  useEffect(() => {
    const id = window.setInterval(() => setIdx((i) => (i + 1) % queries.length), 2500);
    return () => clearInterval(id);
  }, [queries.length]);

  return (
    <div className="flex h-full flex-col justify-center gap-2.5 p-5">
      <div className="flex items-center gap-2 rounded-xl bg-[#FFFFFF] px-3.5 py-2 text-[12px] text-[#141414] shadow-[0_1px_4px_rgba(0,0,0,0.04)]">
        <UiIcon name="search" size={13} className="shrink-0 text-[#8A8A8A]" />
        <span key={queries[idx]} className="dm-word-swap truncate font-medium">
          {queries[idx]}
        </span>
      </div>
      <div
        key={answers[idx]}
        className="dm-soft-pop flex items-center justify-between gap-2 rounded-xl bg-[#ECFDF3] px-3.5 py-2 text-[11.5px] font-medium text-[#0E7047]"
      >
        <span className="truncate">{answers[idx]}</span>
        <span className="shrink-0 text-[10.5px] opacity-80">Source</span>
      </div>
    </div>
  );
}

function AnimPlan() {
  const [step, setStep] = useState(0);
  const rows = [
    "1. Key market findings",
    "2. Customer insights",
    "3. Recommended actions",
  ];

  useEffect(() => {
    const id = window.setInterval(() => setStep((s) => (s + 1) % 5), 900);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="flex h-full flex-col justify-center gap-1.5 p-4">
      <p className="mb-0.5 px-1 text-[11px] font-medium text-[#737373]">
        Market Research Report
      </p>
      {rows.map((r, i) => {
        const done = step >= i + 1;
        return (
          <div
            key={r}
            className="flex items-center justify-between rounded-lg bg-[#FFFFFF] px-3 py-1.5 text-[12px] transition-all duration-300"
          >
            <span className={done ? "font-medium text-[#141414]" : "text-[#9A9A9A]"}>{r}</span>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-medium transition-colors ${
                done ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#F3F3F3] text-[#8A8A8A]"
              }`}
            >
              {done ? "✓" : "…"}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function AnimGenerate() {
  const docTypes = ["Project Proposal", "Business Plan", "Research Paper", "Summary Brief"];
  const [active, setActive] = useState(0);

  useEffect(() => {
    const id = window.setInterval(() => setActive((a) => (a + 1) % docTypes.length), 1900);
    return () => clearInterval(id);
  }, [docTypes.length]);

  return (
    <div className="flex h-full flex-col justify-center gap-2.5 p-5">
      <div className="flex items-center justify-between gap-2">
        <span
          key={docTypes[active]}
          className="dm-word-swap rounded-full bg-[#141414] px-3 py-1 text-[11px] font-medium text-white"
        >
          {docTypes[active]}
        </span>
        <span className="text-[11px] font-medium text-[#0E7047]">Drafting…</span>
      </div>
      <div className="space-y-1.5 rounded-xl bg-[#FFFFFF] p-3">
        <div className="h-2 w-3/4 animate-pulse rounded bg-[#141414]/15" />
        <div className="h-2 w-full animate-pulse rounded bg-[#141414]/10" />
        <div className="h-2 w-5/6 animate-pulse rounded bg-[#141414]/10" />
      </div>
    </div>
  );
}

function AnimVersions() {
  const [ver, setVer] = useState(2);

  useEffect(() => {
    const id = window.setInterval(() => setVer((v) => (v >= 4 ? 2 : v + 1)), 1700);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="flex h-full flex-col justify-center gap-2 p-5">
      <div className="flex items-center gap-1.5">
        <span className="rounded-md bg-[#FFFFFF] px-2 py-0.5 text-[11px] font-medium text-[#525252]">
          Business Plan
        </span>
        <span
          key={ver}
          className="dm-soft-pop ml-auto rounded-full bg-[#ECFDF3] px-2.5 py-0.5 font-mono-tech text-[10.5px] font-medium text-[#0E7047]"
        >
          v{ver} saved
        </span>
      </div>
      <div className="flex items-center justify-between rounded-xl bg-[#FFFFFF] px-3.5 py-2 text-[12px] text-[#525252]">
        <span>
          Compare v{ver - 1} → v{ver}
        </span>
        <span className="font-medium text-[#141414]">Restore</span>
      </div>
    </div>
  );
}

function AnimRelationships() {
  const [pulse, setPulse] = useState(0);
  const nodes = ["Dates", "Budget", "Goals", "Decisions"];

  useEffect(() => {
    const id = window.setInterval(() => setPulse((p) => (p + 1) % 4), 1050);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="flex h-full flex-col justify-center gap-3 p-5">
      <div className="flex items-center justify-between gap-1">
        {nodes.map((n, i) => (
          <div key={n} className="flex flex-1 items-center">
            <span
              className={`flex h-9 w-full items-center justify-center rounded-xl px-1 text-[11px] font-semibold transition-all duration-300 ${
                pulse === i
                  ? i === 1
                    ? "bg-[#FFF8EB] text-[#9A6700] ring-1 ring-[#E7CFA5]"
                    : "bg-[#141414] text-white"
                  : "bg-[#FFFFFF] text-[#525252]"
              }`}
            >
              {n}
            </span>
            {i < nodes.length - 1 && (
              <span className="mx-1 h-[2px] w-2 shrink-0 rounded bg-[#D4D4D4]" />
            )}
          </div>
        ))}
      </div>
      <div className="flex items-center justify-between rounded-xl bg-[#FFF8EB] px-3 py-1.5 text-[11.5px] text-[#9A6700]">
        <span className="font-medium">
          {pulse === 1 ? "Budget mismatch spotted" : "Checking related documents…"}
        </span>
        <span className="text-[10.5px]">Review</span>
      </div>
    </div>
  );
}

function AnimSync() {
  const [phase, setPhase] = useState(0);

  useEffect(() => {
    const id = window.setInterval(() => setPhase((p) => (p + 1) % 4), 1700);
    return () => clearInterval(id);
  }, []);

  const approved = phase >= 2;
  const formats = ["PDF", "Word", "Markdown"];

  return (
    <div className="grid h-full grid-cols-1 items-center gap-4 p-5 sm:grid-cols-2 sm:p-7">
      <div
        className={`flex items-center justify-between gap-3 rounded-2xl px-4 py-3.5 transition-all duration-400 ${
          approved ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#FFFFFF] text-[#141414]"
        }`}
      >
        <div>
          <p className="text-[13px] font-semibold">
            {approved ? "✓ Timeline updated" : "Project timeline update"}
          </p>
          <p className="text-[11.5px] opacity-75">
            {approved ? "Only affected sections changed" : "2 sections need your review"}
          </p>
        </div>
        <span
          className={`shrink-0 rounded-full px-3 py-1 text-[11px] font-medium transition-colors ${
            approved ? "bg-[#0E7047] text-white" : "bg-[#141414] text-white"
          }`}
        >
          {approved ? "Updated" : "Approve"}
        </span>
      </div>

      <div className="flex items-center justify-center gap-2 sm:justify-end">
        {formats.map((f, i) => {
          const lit = approved && i <= (phase === 3 ? 2 : 1);
          return (
            <span
              key={f}
              className={`rounded-full px-4 py-2 text-[12.5px] font-semibold transition-all duration-300 ${
                lit ? "scale-105 bg-[#141414] text-white" : "bg-[#FFFFFF] text-[#525252]"
              }`}
            >
              {lit ? `✓ ${f}` : f}
            </span>
          );
        })}
      </div>
    </div>
  );
}

interface Capability {
  num: string;
  icon: IconName;
  title: string;
  desc: string;
  visual: React.ReactNode;
  wide?: boolean;
}

const CAPABILITIES: Capability[] = [
  {
    num: "01",
    icon: "upload",
    title: "Bring everything together",
    desc: "Import PDFs, docs, sheets, slides, videos, links, and notes into one place.",
    visual: <AnimSources />,
  },
  {
    num: "02",
    icon: "search",
    title: "Find what matters",
    desc: "Search every file at once and trace every fact back to its source.",
    visual: <AnimSearch />,
  },
  {
    num: "03",
    icon: "layers",
    title: "Plan before you create",
    desc: "Describe your goal, review the outline, and approve before drafting.",
    visual: <AnimPlan />,
  },
  {
    num: "04",
    icon: "file",
    title: "Create finished documents",
    desc: "Turn scattered notes into reports, proposals, plans, and guides.",
    visual: <AnimGenerate />,
  },
  {
    num: "05",
    icon: "edit",
    title: "Refine with full history",
    desc: "Edit richly, compare versions, and restore earlier drafts anytime.",
    visual: <AnimVersions />,
  },
  {
    num: "06",
    icon: "git-branch",
    title: "Catch gaps & conflicts",
    desc: "Spot mismatched dates, budgets, or missing details across docs.",
    visual: <AnimRelationships />,
  },
  {
    num: "07",
    icon: "download",
    title: "Keep work up to date",
    desc: "Approve suggested updates selectively and export clean PDF, Word, or Markdown.",
    visual: <AnimSync />,
    wide: true,
  },
];

interface CategoryPreview {
  id: string;
  label: string;
  docTitle: string;
  summary: string;
  sections: string[];
  sources: string[];
}

const CATEGORIES: CategoryPreview[] = [
  {
    id: "business",
    label: "Business",
    docTitle: "Annual Business Plan",
    summary: "Reports, proposals, SOPs, and executive summaries.",
    sections: ["1. Executive summary", "2. Market & goals", "3. Budget forecast"],
    sources: ["Budget.xlsx", "Q3 Deck.pptx"],
  },
  {
    id: "research",
    label: "Research",
    docTitle: "Market Research Report",
    summary: "Research papers, literature reviews, and study reports.",
    sections: ["1. Key findings", "2. Source citations", "3. Conclusions"],
    sources: ["Survey.pdf", "Interviews.docx"],
  },
  {
    id: "projects",
    label: "Projects",
    docTitle: "Quarterly Project Plan",
    summary: "Project plans, progress updates, and requirements.",
    sections: ["1. Scope & owners", "2. Milestones", "3. Open risks"],
    sources: ["Kickoff Notes.docx", "Timeline.xlsx"],
  },
  {
    id: "technical",
    label: "Technical",
    docTitle: "Product Specification",
    summary: "Specifications, architecture docs, and API guides.",
    sections: ["1. System overview", "2. Data & flows", "3. Test checklist"],
    sources: ["Spec v2.pdf", "Schema.sql"],
  },
  {
    id: "general",
    label: "General",
    docTitle: "Team Onboarding Guide",
    summary: "Summaries, briefs, guides, and structured notes.",
    sections: ["1. Getting started", "2. Key contacts", "3. FAQ"],
    sources: ["Handbook.pdf", "Meeting Notes.txt"],
  },
  {
    id: "custom",
    label: "Custom",
    docTitle: "Your Document, Your Way",
    summary: "Describe any document in plain words and start from an outline.",
    sections: ["1. Custom intro", "2. Tailored sections", "3. Next steps"],
    sources: ["Any uploaded file", "Web link"],
  },
];

export function ProductFeaturesGrid() {
  const [selectedId, setSelectedId] = useState("business");
  const activeCat = CATEGORIES.find((c) => c.id === selectedId) ?? CATEGORIES[0];

  return (
    <section id="features" className="pb-24 sm:pb-32">
      <div className="mb-12 max-w-2xl">
        <h2 className="text-[28px] leading-[1.12] font-semibold tracking-[-0.03em] text-[#141414] sm:text-[40px]">
          Everything you need to turn information into meaningful work.
        </h2>
        <p className="mt-3 text-[15px] leading-[1.55] text-[#666666] sm:text-[16.5px]">
          One workspace to gather sources, create structured docs, and keep them accurate.
        </p>
        <div className="mt-4 flex flex-wrap gap-1.5">
          {["PDF", "Word", "Excel", "Slides", "Images", "Videos", "Web", "Notes"].map((t) => (
            <span
              key={t}
              className="rounded-full bg-[#F5F5F5] px-2.5 py-0.5 text-[11.5px] font-medium text-[#525252]"
            >
              {t}
            </span>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-x-6 gap-y-10 md:grid-cols-2 lg:grid-cols-3">
        {CAPABILITIES.map((item) => (
          <div
            key={item.num}
            className={`group flex flex-col ${item.wide ? "md:col-span-2 lg:col-span-3" : ""}`}
          >
            <div
              className={`overflow-hidden rounded-[22px] bg-[#F5F5F5] transition-colors duration-300 group-hover:bg-[#EFEFEF] ${
                item.wide ? "min-h-[140px]" : "h-[168px]"
              }`}
            >
              {item.visual}
            </div>
            <div className="mt-3.5 flex items-start gap-3 px-0.5">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#F3F3F3] text-[#141414]">
                <UiIcon name={item.icon} size={15} />
              </span>
              <div>
                <p className="font-mono-tech text-[11px] font-medium text-[#8A8A8A]">
                  {item.num}
                </p>
                <h3 className="mt-0.5 text-[15px] font-semibold leading-snug text-[#141414]">
                  {item.title}
                </h3>
                <p className="mt-0.5 max-w-2xl text-[13px] leading-[1.45] text-[#666666]">
                  {item.desc}
                </p>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Interactive Document Categories Showcase */}
      <div className="mt-20 rounded-[28px] bg-[#F5F5F5] p-6 sm:p-10">
        <div className="flex flex-col justify-between gap-5 lg:flex-row lg:items-end">
          <div className="max-w-lg">
            <h3 className="text-[24px] leading-[1.15] font-semibold tracking-[-0.025em] text-[#141414] sm:text-[30px]">
              Built for every kind of document.
            </h3>
            <p className="mt-1.5 text-[14.5px] text-[#666666]">
              Pick a category to preview how DocuMind organizes your work.
            </p>
          </div>

          <div role="tablist" aria-label="Document categories" className="flex flex-wrap gap-2">
            {CATEGORIES.map((cat) => {
              const active = cat.id === selectedId;
              return (
                <button
                  key={cat.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setSelectedId(cat.id)}
                  className={`rounded-full px-4 py-1.5 text-[13px] font-medium transition-all ${
                    active
                      ? "bg-[#141414] text-[#FFFFFF]"
                      : "bg-[#FFFFFF] text-[#525252] hover:text-[#141414]"
                  }`}
                >
                  {cat.label}
                </button>
              );
            })}
          </div>
        </div>

        <div
          key={activeCat.id}
          className="dm-slide-next mt-7 grid grid-cols-1 items-center gap-6 rounded-[20px] bg-[#FFFFFF] p-6 sm:p-8 md:grid-cols-[1fr_1.1fr]"
        >
          <div>
            <span className="rounded-full bg-[#F3F3F3] px-3 py-1 text-[11.5px] font-medium text-[#525252]">
              {activeCat.label}
            </span>
            <h4 className="mt-3 text-[22px] font-semibold tracking-[-0.02em] text-[#141414]">
              {activeCat.docTitle}
            </h4>
            <p className="mt-1.5 text-[14.5px] text-[#666666]">{activeCat.summary}</p>
            <div className="mt-5 flex flex-wrap items-center gap-2">
              <span className="text-[12px] text-[#8A8A8A]">From</span>
              {activeCat.sources.map((src) => (
                <span
                  key={src}
                  className="rounded-full bg-[#ECFDF3] px-3 py-0.5 text-[12px] font-medium text-[#0E7047]"
                >
                  {src}
                </span>
              ))}
            </div>
          </div>

          <div className="space-y-2.5">
            {activeCat.sections.map((sec, idx) => (
              <div
                key={sec}
                style={{ animationDelay: `${idx * 70}ms` }}
                className="dm-soft-pop flex items-center justify-between rounded-xl bg-[#F6F6F6] px-4 py-3 text-[13.5px] font-medium text-[#141414]"
              >
                <span>{sec}</span>
                <span className="h-2 w-2 rounded-full bg-[#0E7047]" />
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
