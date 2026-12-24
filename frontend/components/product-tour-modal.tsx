"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { DocuMindMark, UiIcon } from "@/components/ui-icons";

interface ProductTourModalProps {
  open: boolean;
  onComplete: () => void;
  onSkip: () => void;
}

const SLIDE_DURATION_MS = 7600;

interface TourSlide {
  id: string;
  label: string;
  title: string;
  description: string;
  highlight: string;
  render: (active: boolean) => React.ReactNode;
}

/* ------------------------------------------------------------------ */
/* Slide 1: Drop in notes, PDFs, links — watches them organize live    */
/* ------------------------------------------------------------------ */
function SlideCollect({ active }: { active: boolean }) {
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (!active) return;
    const timers = [
      window.setTimeout(() => setStep(1), 220),
      window.setTimeout(() => setStep(2), 720),
      window.setTimeout(() => setStep(3), 1220),
      window.setTimeout(() => setStep(4), 1720),
      window.setTimeout(() => setStep(5), 2450),
    ];
    return () => timers.forEach(clearTimeout);
  }, [active]);

  const files = [
    { name: "Q3 Project Brief.pdf", kind: "PDF", showAt: 1 },
    { name: "Team Meeting Notes.docx", kind: "DOC", showAt: 2 },
    { name: "Budget & Timeline.xlsx", kind: "XLS", showAt: 3 },
    { name: "Customer Research Link", kind: "WEB", showAt: 4 },
  ];

  return (
    <div className="w-full rounded-2xl bg-[#FFFFFF] p-5 shadow-[0_2px_16px_rgba(20,20,20,0.06)]">
      <div className="mb-3.5 flex items-center justify-between">
        <span className="text-[13px] font-semibold text-[#141414]">Your project folder</span>
        <span className="rounded-full bg-[#F3F3F3] px-2.5 py-0.5 text-[11px] font-medium text-[#666666]">
          {step >= 5 ? "All ready" : `${Math.min(step, 4)} added`}
        </span>
      </div>

      <div className="space-y-2.5">
        {files.map((file) => {
          const visible = step >= file.showAt;
          const ready = step >= file.showAt + 1 || step >= 5;
          return (
            <div
              key={file.name}
              className={`flex items-center justify-between rounded-xl bg-[#F5F5F5] px-3.5 py-3 transition-all duration-500 ${
                visible ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
              }`}
            >
              <div className="flex min-w-0 items-center gap-3">
                <span className="inline-flex h-7 w-10 shrink-0 items-center justify-center rounded-lg bg-[#FFFFFF] text-[10px] font-semibold text-[#525252]">
                  {file.kind}
                </span>
                <span className="truncate text-[13.5px] font-medium text-[#141414]">{file.name}</span>
              </div>
              <span
                className={`shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-all duration-300 ${
                  ready
                    ? "bg-[#ECFDF3] text-[#0E7047]"
                    : "bg-[#FFFFFF] text-[#737373]"
                }`}
              >
                {ready ? "Ready" : "Reading…"}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Slide 2: Typing a natural request → outline builds itself live      */
/* ------------------------------------------------------------------ */
function SlideOutline({ active }: { active: boolean }) {
  const prompt = "Turn my notes into a clear project proposal";
  const [typed, setTyped] = useState("");
  const [stage, setStage] = useState(0);

  useEffect(() => {
    if (!active) return;
    let idx = 0;
    const typing = window.setInterval(() => {
      idx += 1;
      setTyped(prompt.slice(0, idx));
      if (idx >= prompt.length) {
        window.clearInterval(typing);
      }
    }, 36);

    const t1 = window.setTimeout(() => setStage(1), 1650);
    const t2 = window.setTimeout(() => setStage(2), 2050);
    const t3 = window.setTimeout(() => setStage(3), 2450);
    const t4 = window.setTimeout(() => setStage(4), 2850);

    return () => {
      window.clearInterval(typing);
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
      clearTimeout(t4);
    };
  }, [active]);

  const sections = [
    ["1", "Executive summary", "2 sources"],
    ["2", "Goals & timeline", "3 sources"],
    ["3", "Key findings", "4 sources"],
    ["4", "Recommended next steps", "2 sources"],
  ];

  return (
    <div className="w-full rounded-2xl bg-[#FFFFFF] p-5 shadow-[0_2px_16px_rgba(20,20,20,0.06)]">
      <div className="flex items-center gap-2.5 rounded-xl border border-[#EAEAEA] bg-[#FAFAFA] px-3.5 py-2.5">
        <span className="h-2 w-2 shrink-0 rounded-full bg-[#141414]" />
        <span className="truncate text-[13.5px] text-[#141414]">
          {typed}
          <span className="dm-cursor ml-0.5 inline-block h-4 w-[1.5px] bg-[#141414] align-middle" />
        </span>
      </div>

      <div className="mt-4 space-y-2">
        {sections.map(([num, title, refs], idx) => {
          const shown = stage >= idx + 1;
          return (
            <div
              key={num}
              className={`flex items-center justify-between rounded-xl bg-[#F5F5F5] px-3.5 py-2.5 transition-all duration-400 ${
                shown ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
              }`}
            >
              <div className="flex items-center gap-2.5">
                <span className="text-[12px] font-semibold text-[#8A8A8A]">{num}.</span>
                <span className="text-[13.5px] font-medium text-[#141414]">{title}</span>
              </div>
              <span className="text-[11.5px] text-[#737373]">{refs}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Slide 3: Smooth live writing + version saved + export pills light   */
/* ------------------------------------------------------------------ */
function SlideWrite({ active }: { active: boolean }) {
  const full = "Launch is planned for April 2 with final team review one week prior.";
  const [text, setText] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!active) return;
    let idx = 0;
    const typing = window.setInterval(() => {
      idx += 1;
      setText(full.slice(0, idx));
      if (idx >= full.length) {
        window.clearInterval(typing);
        window.setTimeout(() => setSaved(true), 260);
      }
    }, 32);
    return () => window.clearInterval(typing);
  }, [active]);

  return (
    <div className="w-full rounded-2xl bg-[#FFFFFF] p-5 shadow-[0_2px_16px_rgba(20,20,20,0.06)]">
      <div className="mb-3.5 flex items-center justify-between border-b border-[#F0F0F0] pb-2.5">
        <div className="flex items-center gap-1.5 text-[12px] text-[#666666]">
          <span className="rounded bg-[#F3F3F3] px-2 py-0.5 font-semibold text-[#141414]">B</span>
          <span className="px-2 py-0.5 italic">I</span>
          <span className="px-2 py-0.5">List</span>
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-all duration-300 ${
            saved ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#F3F3F3] text-[#666666]"
          }`}
        >
          {saved ? "Saved · v2" : "Editing…"}
        </span>
      </div>

      <h3 className="text-[15px] font-semibold text-[#141414]">Project Timeline</h3>
      <p className="mt-2 min-h-[54px] text-[14px] leading-[1.6] text-[#404040]">
        {text}
        {!saved && <span className="dm-cursor ml-0.5 inline-block h-4 w-[1.5px] bg-[#141414] align-middle" />}
      </p>

      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[#F0F0F0] pt-3.5">
        <span className="text-[12px] text-[#8A8A8A]">Export as</span>
        {["PDF", "Word", "Markdown"].map((fmt, i) => (
          <span
            key={fmt}
            style={{ transitionDelay: saved ? `${i * 110}ms` : "0ms" }}
            className={`rounded-full px-3 py-1 text-[12px] font-medium transition-all duration-300 ${
              saved ? "bg-[#141414] text-[#FFFFFF]" : "bg-[#F3F3F3] text-[#666666]"
            }`}
          >
            {fmt}
          </span>
        ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Slide 4: Spots conflicting info across two files automatically      */
/* ------------------------------------------------------------------ */
function SlideSync({ active }: { active: boolean }) {
  const [stage, setStage] = useState(0);

  useEffect(() => {
    if (!active) return;
    const t1 = window.setTimeout(() => setStage(1), 350);
    const t2 = window.setTimeout(() => setStage(2), 1100);
    const t3 = window.setTimeout(() => setStage(3), 2050);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
    };
  }, [active]);

  return (
    <div className="w-full space-y-2.5 rounded-2xl bg-[#FFFFFF] p-5 shadow-[0_2px_16px_rgba(20,20,20,0.06)]">
      <div
        className={`flex items-center justify-between rounded-xl bg-[#F5F5F5] px-4 py-3 transition-all duration-400 ${
          stage >= 1 ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
        }`}
      >
        <span className="text-[13px] font-medium text-[#141414]">Meeting Notes</span>
        <span className="rounded-full bg-[#FFFFFF] px-2.5 py-0.5 text-[12px] text-[#525252]">
          Due March 15
        </span>
      </div>

      <div
        className={`flex items-center justify-between rounded-xl bg-[#FFF8EB] px-4 py-3 transition-all duration-400 ${
          stage >= 2 ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
        }`}
      >
        <span className="text-[13px] font-medium text-[#141414]">Updated Proposal</span>
        <span className="rounded-full bg-[#FFFFFF] px-2.5 py-0.5 text-[12px] font-medium text-[#9A6700]">
          Due April 2
        </span>
      </div>

      <div
        className={`rounded-xl bg-[#141414] px-4 py-3.5 text-[#FFFFFF] transition-all duration-500 ${
          stage >= 3 ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-[13px] font-medium">Date mismatch found</span>
          <span className="rounded-full bg-white/15 px-2.5 py-0.5 text-[11px]">Review update</span>
        </div>
        <p className="mt-1 text-[12px] text-white/75">
          Nothing changes until you approve it.
        </p>
      </div>
    </div>
  );
}

const TOUR_SLIDES: TourSlide[] = [
  {
    id: "collect",
    label: "Collect",
    title: "All your files.\nIn one calm place.",
    description:
      "Bring PDFs, notes, spreadsheets, slide decks, and web links into one shared workspace. DocuMind reads and organizes everything so you can find what matters fast.",
    highlight: "Works with every file your team uses",
    render: (active) => <SlideCollect active={active} />,
  },
  {
    id: "outline",
    label: "Outline",
    title: "Start from an idea.\nSee the plan first.",
    description:
      "Ask in plain English for a report, proposal, summary, or guide. Review the outline and approve it before anything is drafted — so you stay in control.",
    highlight: "Clear outlines before drafting begins",
    render: (active) => <SlideOutline active={active} />,
  },
  {
    id: "write",
    label: "Write",
    title: "Edit freely.\nKeep every version.",
    description:
      "Refine sections with clean formatting, revisit earlier drafts anytime, and export finished documents to PDF, Word, or Markdown in a single click.",
    highlight: "One-click PDF, Word & Markdown export",
    render: (active) => <SlideWrite active={active} />,
  },
  {
    id: "sync",
    label: "Stay in sync",
    title: "Spot changes.\nNever ship stale docs.",
    description:
      "When a date, budget, or detail changes in one file, DocuMind flags mismatches across the rest and suggests clean updates you approve first.",
    highlight: "Always reviewed by you before updating",
    render: (active) => <SlideSync active={active} />,
  },
];

export function ProductTourModal({ open, onComplete, onSkip }: ProductTourModalProps) {
  const [stepIndex, setStepIndex] = useState(0);
  const [direction, setDirection] = useState<"next" | "prev">("next");
  const [cycleKey, setCycleKey] = useState(0);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const restoreFocusRef = useRef<HTMLElement | null>(null);

  const handleClose = useCallback(
    (isComplete: boolean) => {
      setStepIndex(0);
      if (isComplete) onComplete();
      else onSkip();
      requestAnimationFrame(() => restoreFocusRef.current?.focus());
    },
    [onComplete, onSkip],
  );

  const goNext = useCallback(() => {
    setDirection("next");
    setCycleKey((k) => k + 1);
    setStepIndex((curr) => {
      if (curr >= TOUR_SLIDES.length - 1) {
        return curr;
      }
      return curr + 1;
    });
  }, []);

  const goNextOrFinish = useCallback(() => {
    if (stepIndex >= TOUR_SLIDES.length - 1) {
      handleClose(true);
    } else {
      goNext();
    }
  }, [goNext, handleClose, stepIndex]);

  const goBack = useCallback(() => {
    setDirection("prev");
    setCycleKey((k) => k + 1);
    setStepIndex((curr) => Math.max(0, curr - 1));
  }, []);

  const jumpTo = useCallback(
    (idx: number) => {
      setDirection(idx >= stepIndex ? "next" : "prev");
      setCycleKey((k) => k + 1);
      setStepIndex(idx);
    },
    [stepIndex],
  );

  // Auto-advance continuously across all 4 slides immediately on open (never pauses on hover/back)
  useEffect(() => {
    if (!open) return;
    if (stepIndex >= TOUR_SLIDES.length - 1) return;
    const timer = window.setTimeout(() => {
      setDirection("next");
      setCycleKey((k) => k + 1);
      setStepIndex((curr) => Math.min(TOUR_SLIDES.length - 1, curr + 1));
    }, SLIDE_DURATION_MS);
    return () => clearTimeout(timer);
  }, [open, stepIndex, cycleKey]);

  // Keyboard navigation & focus management
  useEffect(() => {
    if (!open) return;
    restoreFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const timer = window.setTimeout(() => {
      dialogRef.current?.querySelector<HTMLButtonElement>("button")?.focus();
    }, 10);

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        handleClose(false);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        goNextOrFinish();
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        goBack();
      } else if (event.key === "Enter") {
        const tag = (document.activeElement?.tagName || "").toLowerCase();
        if (tag !== "button" && tag !== "a") {
          event.preventDefault();
          goNextOrFinish();
        }
      } else if (event.key === "Tab" && dialogRef.current) {
        const focusable = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
          ),
        );
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [goBack, goNextOrFinish, handleClose, open]);

  if (!open) return null;

  const slide = TOUR_SLIDES[stepIndex];
  const isLast = stepIndex === TOUR_SLIDES.length - 1;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby="product-tour-title"
    >
      <button
        type="button"
        aria-label="Close product tour"
        onClick={() => handleClose(false)}
        className="fixed inset-0 cursor-default bg-[#141414]/40 backdrop-blur-sm transition-opacity"
      />

      <div
        ref={dialogRef}
        className="dm-modal-card relative z-10 flex max-h-[88vh] w-full max-w-[940px] flex-col overflow-hidden rounded-[28px] bg-[#FFFFFF] shadow-[var(--shadow-modal)]"
      >
        {/* Top bar */}
        <div className="flex shrink-0 items-center justify-between border-b border-[#F0F0F0] px-6 py-4 sm:px-8">
          <div className="flex items-center gap-3">
            <DocuMindMark size={22} />
            <span className="font-mono-tech text-[12px] font-medium text-[#737373]">
              0{stepIndex + 1} / 0{TOUR_SLIDES.length}
            </span>
          </div>

          <button
            type="button"
            onClick={() => handleClose(false)}
            className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-medium text-[#666666] transition-colors hover:bg-[#F3F3F3] hover:text-[#141414]"
          >
            Skip tour
            <UiIcon name="close" size={14} />
          </button>
        </div>

        {/* Main animated showcase */}
        <div className="grid flex-1 grid-cols-1 items-center gap-7 overflow-y-auto px-6 py-8 sm:px-9 md:grid-cols-[1.08fr_0.92fr]">
          <div className="rounded-[24px] bg-[#F5F5F5] p-4 sm:p-6">
            <div
              key={`${slide.id}-visual-${cycleKey}`}
              className={direction === "next" ? "dm-slide-next" : "dm-slide-prev"}
            >
              {slide.render(true)}
            </div>
          </div>

          <div
            key={`${slide.id}-copy-${cycleKey}`}
            className={direction === "next" ? "dm-slide-next" : "dm-slide-prev"}
          >
            <p className="mb-2 text-[13px] font-medium text-[#8A8A8A]">{slide.label}</p>
            <h2
              id="product-tour-title"
              className="whitespace-pre-line text-[30px] leading-[1.08] font-semibold tracking-[-0.03em] text-[#141414] sm:text-[36px]"
            >
              {slide.title}
            </h2>
            <p className="mt-4 text-[15px] leading-[1.6] text-[#666666]">{slide.description}</p>
            <div className="mt-5 inline-flex items-center gap-2 rounded-full bg-[#F5F5F5] px-3.5 py-1.5 text-[12.5px] font-medium text-[#404040]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#141414]" />
              {slide.highlight}
            </div>
          </div>
        </div>

        {/* Bottom stepper with live auto-advance progress bar */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-[#F0F0F0] px-6 py-4 sm:px-8">
          <div className="flex items-center gap-2" role="tablist" aria-label="Tour slides">
            {TOUR_SLIDES.map((item, idx) => {
              const isActive = idx === stepIndex;
              const isPast = idx < stepIndex;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  aria-label={`Slide ${idx + 1}: ${item.label}`}
                  onClick={() => jumpTo(idx)}
                  className="py-2 focus:outline-none"
                >
                  <span
                    className={`relative block h-1.5 overflow-hidden rounded-full transition-all duration-300 ${
                      isActive ? "w-10 bg-[#E5E5E5]" : isPast ? "w-4 bg-[#141414]" : "w-2 bg-[#DCDCDC]"
                    }`}
                  >
                    {isActive && (
                      <span
                        key={`${slide.id}-bar-${cycleKey}`}
                        className={
                          isLast
                            ? "block h-full w-full rounded-full bg-[#141414]"
                            : "dm-progress-bar block h-full w-full rounded-full bg-[#141414]"
                        }
                        style={
                          isLast
                            ? undefined
                            : { animationDuration: `${SLIDE_DURATION_MS}ms` }
                        }
                      />
                    )}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={goBack}
              disabled={stepIndex === 0}
              className="inline-flex h-10 items-center gap-1.5 rounded-full bg-[#F3F3F3] px-4 text-[14px] font-medium text-[#141414] transition-colors hover:bg-[#E8E8E8] disabled:cursor-not-allowed disabled:opacity-40"
            >
              <UiIcon name="arrow-left" size={14} />
              Back
            </button>
            <button
              type="button"
              onClick={goNextOrFinish}
              className="inline-flex h-10 items-center gap-1.5 rounded-full bg-[#141414] px-5 text-[14px] font-medium text-[#FFFFFF] transition-colors hover:bg-[#2C2C2C]"
            >
              {isLast ? "Get started" : "Next"}
              {isLast ? <UiIcon name="check" size={14} /> : <UiIcon name="arrow-right" size={14} />}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
