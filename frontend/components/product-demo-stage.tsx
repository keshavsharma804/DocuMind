"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { DocuMindMark } from "@/components/ui-icons";

type SceneId = "collect" | "plan" | "write" | "sync";

const SCENES: { id: SceneId; label: string }[] = [
  { id: "collect", label: "Collect" },
  { id: "plan", label: "Plan" },
  { id: "write", label: "Write" },
  { id: "sync", label: "Stay in sync" },
];

const SCENE_DURATION_MS = 6400;

interface CursorState {
  x: number;
  y: number;
  visible: boolean;
  clicking: boolean;
}

/** Measures the exact center (in px) of a target element inside containerRef. */
function measureCenter(
  container: HTMLElement | null,
  target: HTMLElement | null,
): { x: number; y: number } | null {
  if (!container || !target) return null;
  const cRect = container.getBoundingClientRect();
  const tRect = target.getBoundingClientRect();
  return {
    x: tRect.left - cRect.left + tRect.width / 2,
    y: tRect.top - cRect.top + tRect.height / 2,
  };
}

/** Crisp pointer SVG whose tip sits precisely at (x, y) in parent px coordinates. */
function DemoCursor({ state }: { state: CursorState }) {
  if (!state.visible) return null;
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute top-0 left-0 z-30 transition-transform duration-[620ms] ease-[cubic-bezier(0.22,1,0.36,1)]"
      style={{ transform: `translate(${Math.round(state.x)}px, ${Math.round(state.y)}px)` }}
    >
      {state.clicking && (
        <span className="dm-ripple absolute top-0 left-0 h-7 w-7 rounded-full border-2 border-[#141414]/45 bg-[#141414]/10" />
      )}
      <svg
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        className={`-mt-[3px] -ml-[4px] drop-shadow-[0_3px_6px_rgba(0,0,0,0.22)] transition-transform duration-150 ${
          state.clicking ? "scale-90" : "scale-100"
        }`}
      >
        <path
          d="M4 3l15 10.6-6.6 1L9 21 4 3Z"
          fill="#141414"
          stroke="#FFFFFF"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
      </svg>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Scene 1: Collect — cursor clicks EXACTLY on "+ Add files"          */
/* ------------------------------------------------------------------ */
function SceneCollect() {
  const containerRef = useRef<HTMLDivElement>(null);
  const addBtnRef = useRef<HTMLDivElement>(null);
  const firstCardRef = useRef<HTMLDivElement>(null);

  const [phase, setPhase] = useState(0);
  const [cursor, setCursor] = useState<CursorState>({
    x: 240,
    y: 120,
    visible: false,
    clicking: false,
  });

  const moveTo = useCallback((el: HTMLElement | null, clicking = false) => {
    const pos = measureCenter(containerRef.current, el);
    if (pos) setCursor({ x: pos.x, y: pos.y, visible: true, clicking });
  }, []);

  useEffect(() => {
    const timers = [
      window.setTimeout(() => moveTo(addBtnRef.current, false), 220),
      window.setTimeout(() => moveTo(addBtnRef.current, true), 980),
      window.setTimeout(() => {
        moveTo(addBtnRef.current, false);
        setPhase(1);
      }, 1260),
      window.setTimeout(() => {
        setPhase(2);
        moveTo(firstCardRef.current, false);
      }, 1900),
      window.setTimeout(() => setPhase(3), 2550),
      window.setTimeout(() => setPhase(4), 3200),
      window.setTimeout(() => setPhase(5), 4000),
    ];
    return () => timers.forEach(clearTimeout);
  }, [moveTo]);

  const files = [
    { name: "Q3 Project Brief.pdf", kind: "PDF", sub: "PDF document", show: 1, ready: 2 },
    { name: "Team Meeting Notes.docx", kind: "DOC", sub: "Word document", show: 2, ready: 3 },
    { name: "Budget & Timeline.xlsx", kind: "XLS", sub: "Spreadsheet", show: 3, ready: 4 },
    { name: "Customer Research Link", kind: "WEB", sub: "Web article", show: 4, ready: 5 },
  ];

  return (
    <div ref={containerRef} className="relative h-full min-h-[296px] p-5 sm:p-8">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-[15px] font-semibold text-[#141414]">Project sources</h3>
          <p className="text-[12.5px] text-[#737373]">Drop PDFs, notes, spreadsheets, or links</p>
        </div>
        <div
          ref={addBtnRef}
          className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12.5px] font-medium transition-all duration-200 ${
            cursor.clicking
              ? "scale-95 bg-[#2C2C2C] text-[#FFFFFF]"
              : "bg-[#141414] text-[#FFFFFF]"
          }`}
        >
          <span>+ Add files</span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {files.map((f, idx) => {
          const shown = phase >= f.show;
          const ready = phase >= f.ready;
          return (
            <div
              key={f.name}
              ref={idx === 0 ? firstCardRef : undefined}
              className={`flex items-center justify-between rounded-2xl bg-[#F6F6F6] px-4 py-3.5 transition-all duration-500 ${
                shown ? "translate-y-0 opacity-100" : "translate-y-3 opacity-0"
              }`}
            >
              <div className="flex min-w-0 items-center gap-3">
                <span className="inline-flex h-8 w-10 shrink-0 items-center justify-center rounded-lg bg-[#FFFFFF] text-[10.5px] font-semibold text-[#525252]">
                  {f.kind}
                </span>
                <div className="min-w-0">
                  <p className="truncate text-[13.5px] font-medium text-[#141414]">{f.name}</p>
                  <p className="text-[12px] text-[#737373]">{f.sub}</p>
                </div>
              </div>
              <span
                className={`shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-colors duration-300 ${
                  ready ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#FFFFFF] text-[#737373]"
                }`}
              >
                {ready ? "Ready" : "Reading…"}
              </span>
            </div>
          );
        })}
      </div>

      <DemoCursor state={cursor} />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Scene 2: Plan — cursor clicks input, types, clicks Approve outline */
/* ------------------------------------------------------------------ */
function ScenePlan() {
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLDivElement>(null);
  const approveRef = useRef<HTMLSpanElement>(null);

  const prompt = "Turn my notes into a clear project proposal";
  const [typed, setTyped] = useState("");
  const [stage, setStage] = useState(0);
  const [approved, setApproved] = useState(false);
  const [cursor, setCursor] = useState<CursorState>({
    x: 160,
    y: 40,
    visible: false,
    clicking: false,
  });

  const moveTo = useCallback((el: HTMLElement | null, clicking = false) => {
    const pos = measureCenter(containerRef.current, el);
    if (pos) setCursor({ x: pos.x, y: pos.y, visible: true, clicking });
  }, []);

  useEffect(() => {
    let intervalId: number | undefined;
    const timers = [
      window.setTimeout(() => moveTo(inputRef.current, false), 180),
      window.setTimeout(() => moveTo(inputRef.current, true), 650),
      window.setTimeout(() => {
        moveTo(inputRef.current, false);
        let i = 0;
        intervalId = window.setInterval(() => {
          i += 1;
          setTyped(prompt.slice(0, i));
          if (i >= prompt.length && intervalId) {
            window.clearInterval(intervalId);
          }
        }, 38);
      }, 900),
      window.setTimeout(() => setStage(1), 2550),
      window.setTimeout(() => setStage(2), 2950),
      window.setTimeout(() => setStage(3), 3350),
      window.setTimeout(() => moveTo(approveRef.current, false), 3900),
      window.setTimeout(() => moveTo(approveRef.current, true), 4650),
      window.setTimeout(() => {
        moveTo(approveRef.current, false);
        setApproved(true);
      }, 4900),
    ];
    return () => {
      timers.forEach(clearTimeout);
      if (intervalId) window.clearInterval(intervalId);
    };
  }, [moveTo]);

  const items = [
    ["1", "Executive summary", "2 sources linked"],
    ["2", "Goals & key dates", "3 sources linked"],
    ["3", "Recommended next steps", "2 sources linked"],
  ];

  return (
    <div ref={containerRef} className="relative flex h-full min-h-[296px] flex-col justify-between p-5 sm:p-8">
      <div>
        <div
          ref={inputRef}
          className="flex items-center gap-2.5 rounded-xl border border-[#E5E5E5] bg-[#FAFAFA] px-4 py-3"
        >
          <span className="h-2 w-2 shrink-0 rounded-full bg-[#141414]" />
          <span className="truncate text-[14px] text-[#141414]">
            {typed || <span className="text-[#9A9A9A]">What would you like to create?</span>}
            {!approved && (
              <span className="dm-cursor ml-0.5 inline-block h-4 w-[1.5px] bg-[#141414] align-middle" />
            )}
          </span>
        </div>

        <div className="mt-4 space-y-2.5">
          {items.map(([n, title, refs], idx) => (
            <div
              key={n}
              className={`flex items-center justify-between rounded-xl bg-[#F6F6F6] px-4 py-3 transition-all duration-400 ${
                stage >= idx + 1 ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
              }`}
            >
              <div className="flex items-center gap-3">
                <span className="text-[12.5px] font-semibold text-[#8A8A8A]">{n}.</span>
                <span className="text-[14px] font-medium text-[#141414]">{title}</span>
              </div>
              <span className="text-[12px] text-[#737373]">{refs}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="mt-4 flex items-center justify-end">
        <span
          ref={approveRef}
          className={`inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-[12.5px] font-medium transition-all duration-300 ${
            approved
              ? "bg-[#ECFDF3] text-[#0E7047]"
              : "bg-[#141414] text-[#FFFFFF]"
          }`}
        >
          {approved ? "✓ Outline approved" : "Approve outline"}
        </span>
      </div>

      <DemoCursor state={cursor} />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Scene 3: Write — cursor hits EXACT center of "B" and "PDF"         */
/* ------------------------------------------------------------------ */
function SceneWrite() {
  const containerRef = useRef<HTMLDivElement>(null);
  const boldBtnRef = useRef<HTMLSpanElement>(null);
  const pdfBtnRef = useRef<HTMLSpanElement>(null);
  const textRef = useRef<HTMLParagraphElement>(null);

  const before = "Our launch is scheduled for ";
  const highlight = "April 2";
  const after = ", with final review one week earlier.";
  const full = before + highlight + after;

  const [len, setLen] = useState(0);
  const [boldOn, setBoldOn] = useState(false);
  const [exported, setExported] = useState(false);
  const [cursor, setCursor] = useState<CursorState>({
    x: 260,
    y: 120,
    visible: false,
    clicking: false,
  });

  const moveTo = useCallback((el: HTMLElement | null, clicking = false) => {
    const pos = measureCenter(containerRef.current, el);
    if (pos) setCursor({ x: pos.x, y: pos.y, visible: true, clicking });
  }, []);

  useEffect(() => {
    let idx = 0;
    const interval = window.setInterval(() => {
      idx += 1;
      setLen(idx);
      if (idx >= full.length) window.clearInterval(interval);
    }, 34);

    const timers = [
      window.setTimeout(() => moveTo(textRef.current, false), 300),
      window.setTimeout(() => moveTo(boldBtnRef.current, false), 2600),
      window.setTimeout(() => moveTo(boldBtnRef.current, true), 3320),
      window.setTimeout(() => {
        moveTo(boldBtnRef.current, false);
        setBoldOn(true);
      }, 3560),
      window.setTimeout(() => moveTo(pdfBtnRef.current, false), 4200),
      window.setTimeout(() => moveTo(pdfBtnRef.current, true), 4950),
      window.setTimeout(() => {
        moveTo(pdfBtnRef.current, false);
        setExported(true);
      }, 5200),
    ];

    return () => {
      window.clearInterval(interval);
      timers.forEach(clearTimeout);
    };
  }, [full.length, moveTo]);

  const current = full.slice(0, len);
  const part1 = current.slice(0, before.length);
  const part2 = current.slice(before.length, before.length + highlight.length);
  const part3 = current.slice(before.length + highlight.length);

  return (
    <div ref={containerRef} className="relative h-full min-h-[296px] p-5 sm:p-8">
      <div className="grid grid-cols-1 gap-6 md:grid-cols-[170px_1fr]">
        <div className="hidden space-y-1 border-r border-[#F0F0F0] pr-4 md:block">
          <p className="mb-2 text-[12px] font-medium text-[#8A8A8A]">Sections</p>
          <p className="rounded-lg bg-[#F3F3F3] px-3 py-1.5 text-[13.5px] font-medium text-[#141414]">
            Summary
          </p>
          <p className="px-3 py-1.5 text-[13.5px] text-[#666666]">Timeline</p>
          <p className="px-3 py-1.5 text-[13.5px] text-[#666666]">Budget</p>
        </div>

        <div className="flex flex-col justify-between">
          <div>
            <div className="mb-4 flex items-center justify-between border-b border-[#F0F0F0] pb-3">
              <div className="flex items-center gap-1.5 text-[12.5px]">
                <span
                  ref={boldBtnRef}
                  className={`rounded-md px-2.5 py-0.5 font-semibold transition-colors ${
                    boldOn ? "bg-[#141414] text-[#FFFFFF]" : "bg-[#F3F3F3] text-[#141414]"
                  }`}
                >
                  B
                </span>
                <span className="rounded-md px-2 py-0.5 italic text-[#666666]">I</span>
                <span className="rounded-md px-2 py-0.5 text-[#666666]">List</span>
              </div>
              <span className="rounded-full bg-[#ECFDF3] px-2.5 py-0.5 text-[11.5px] font-medium text-[#0E7047]">
                {exported ? "Saved · Version 2" : "Auto-saving…"}
              </span>
            </div>

            <h3 className="text-[17px] font-semibold tracking-[-0.02em] text-[#141414]">
              Project Summary
            </h3>
            <p ref={textRef} className="mt-2.5 min-h-[60px] max-w-[56ch] text-[14.5px] leading-[1.65] text-[#404040]">
              {part1}
              <span className={boldOn ? "font-semibold text-[#141414]" : ""}>{part2}</span>
              {part3}
              {!exported && (
                <span className="dm-cursor ml-0.5 inline-block h-4 w-[1.5px] bg-[#141414] align-middle" />
              )}
            </p>
          </div>

          <div className="mt-6 flex flex-wrap items-center gap-2 border-t border-[#F0F0F0] pt-4">
            <span className="text-[12px] text-[#8A8A8A]">Export as</span>
            {["PDF", "Word", "Markdown"].map((fmt) => {
              const active = exported && fmt === "PDF";
              return (
                <span
                  key={fmt}
                  ref={fmt === "PDF" ? pdfBtnRef : undefined}
                  className={`rounded-full px-3.5 py-1 text-[12px] font-medium transition-all duration-300 ${
                    active ? "bg-[#0E7047] text-[#FFFFFF]" : "bg-[#F3F3F3] text-[#141414]"
                  }`}
                >
                  {active ? "✓ PDF Ready" : fmt}
                </span>
              );
            })}
          </div>
        </div>
      </div>

      <DemoCursor state={cursor} />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Scene 4: Stay in sync — cursor hits EXACT center of Review update  */
/* ------------------------------------------------------------------ */
function SceneSync() {
  const containerRef = useRef<HTMLDivElement>(null);
  const reviewBtnRef = useRef<HTMLSpanElement>(null);

  const [stage, setStage] = useState(0);
  const [synced, setSynced] = useState(false);
  const [cursor, setCursor] = useState<CursorState>({
    x: 420,
    y: 80,
    visible: false,
    clicking: false,
  });

  const moveTo = useCallback((el: HTMLElement | null, clicking = false) => {
    const pos = measureCenter(containerRef.current, el);
    if (pos) setCursor({ x: pos.x, y: pos.y, visible: true, clicking });
  }, []);

  useEffect(() => {
    const timers = [
      window.setTimeout(() => setStage(1), 350),
      window.setTimeout(() => setStage(2), 1150),
      window.setTimeout(() => setStage(3), 2100),
      window.setTimeout(() => moveTo(reviewBtnRef.current, false), 3000),
      window.setTimeout(() => moveTo(reviewBtnRef.current, true), 3850),
      window.setTimeout(() => {
        moveTo(reviewBtnRef.current, false);
        setSynced(true);
      }, 4100),
    ];
    return () => timers.forEach(clearTimeout);
  }, [moveTo]);

  return (
    <div ref={containerRef} className="relative h-full min-h-[296px] space-y-3 p-5 sm:p-8">
      <div
        className={`flex items-center justify-between rounded-2xl bg-[#F6F6F6] px-5 py-4 transition-all duration-400 ${
          stage >= 1 ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
        }`}
      >
        <div>
          <p className="text-[14px] font-medium text-[#141414]">Team Meeting Notes</p>
          <p className="text-[12px] text-[#737373]">Updated earlier this week</p>
        </div>
        <span
          className={`rounded-full px-3 py-1 text-[12.5px] font-medium transition-colors ${
            synced ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#FFFFFF] text-[#525252]"
          }`}
        >
          {synced ? "Due April 2" : "Due March 15"}
        </span>
      </div>

      <div
        className={`flex items-center justify-between rounded-2xl px-5 py-4 transition-all duration-400 ${
          stage >= 2 ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
        } ${synced ? "bg-[#F6F6F6]" : "bg-[#FFF8EB]"}`}
      >
        <div>
          <p className="text-[14px] font-medium text-[#141414]">Updated Proposal</p>
          <p className="text-[12px] text-[#737373]">Newest document</p>
        </div>
        <span
          className={`rounded-full px-3 py-1 text-[12.5px] font-medium ${
            synced ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#FFFFFF] text-[#9A6700]"
          }`}
        >
          Due April 2
        </span>
      </div>

      <div
        className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl px-5 py-4 transition-all duration-500 ${
          stage >= 3 ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
        } ${synced ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#141414] text-[#FFFFFF]"}`}
      >
        <div>
          <p className="text-[14px] font-semibold">
            {synced ? "✓ Everything is back in sync" : "Two files list different dates"}
          </p>
          <p className={`text-[12px] ${synced ? "text-[#0E7047]/80" : "text-white/75"}`}>
            {synced
              ? "Approved update applied. Older version kept safe."
              : "Nothing changes until you review and approve."}
          </p>
        </div>
        {!synced && (
          <span
            ref={reviewBtnRef}
            className="rounded-full bg-white px-3.5 py-1.5 text-[12px] font-semibold text-[#141414]"
          >
            Review update
          </span>
        )}
      </div>

      <DemoCursor state={cursor} />
    </div>
  );
}

export function ProductDemoStage({ pausedExternal = false }: { pausedExternal?: boolean }) {
  const [scene, setScene] = useState<SceneId>("collect");
  const [paused, setPaused] = useState(false);
  const [playCount, setPlayCount] = useState(0);

  const isPaused = paused || pausedExternal;

  useEffect(() => {
    if (isPaused) return;
    const timer = window.setTimeout(() => {
      setScene((curr) => {
        const idx = SCENES.findIndex((s) => s.id === curr);
        return SCENES[(idx + 1) % SCENES.length].id;
      });
      setPlayCount((c) => c + 1);
    }, SCENE_DURATION_MS);
    return () => clearTimeout(timer);
  }, [scene, isPaused, playCount]);

  return (
    <div className="rounded-[28px] bg-[#F5F5F5] p-4 sm:p-8 lg:p-10">
      <div className="overflow-hidden rounded-[20px] border border-[#EAEAEA] bg-[#FFFFFF]">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#F0F0F0] px-4 py-3 sm:px-7 sm:py-3.5">
          <div className="flex min-w-0 items-center gap-4 sm:gap-6">
            <span className="hidden shrink-0 sm:inline-flex">
              <DocuMindMark size={20} />
            </span>
            <div
              role="tablist"
              aria-label="Interactive product walkthrough"
              className="flex items-center gap-4 overflow-x-auto sm:gap-5"
            >
              {SCENES.map((s) => {
                const active = scene === s.id;
                return (
                  <button
                    key={s.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => {
                      setScene(s.id);
                      setPlayCount((c) => c + 1);
                      setPaused(false);
                    }}
                    className={`relative shrink-0 py-1.5 text-[13px] font-medium transition-colors sm:text-[13.5px] ${
                      active ? "text-[#141414]" : "text-[#8A8A8A] hover:text-[#141414]"
                    }`}
                  >
                    {s.label}
                    {active && (
                      <span className="absolute inset-x-0 bottom-0 h-[2px] overflow-hidden rounded-full bg-[#E5E5E5]">
                        <span
                          key={`${s.id}-${playCount}-${isPaused}`}
                          className={
                            isPaused
                              ? "block h-full w-full bg-[#141414]"
                              : "dm-progress-bar block h-full w-full bg-[#141414]"
                          }
                          style={
                            isPaused
                              ? undefined
                              : { animationDuration: `${SCENE_DURATION_MS}ms` }
                          }
                        />
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          <button
            type="button"
            onClick={() => setPaused((p) => !p)}
            aria-label={paused ? "Play walkthrough" : "Pause walkthrough"}
            className="hidden items-center gap-1.5 rounded-full bg-[#F3F3F3] px-3 py-1 text-[12px] font-medium text-[#525252] transition-colors hover:bg-[#E8E8E8] hover:text-[#141414] sm:inline-flex"
          >
            <span className={`h-1.5 w-1.5 rounded-full ${isPaused ? "bg-[#8A8A8A]" : "bg-[#0E7047]"}`} />
            {paused ? "Play demo" : "Playing"}
          </button>
        </div>

        <div key={`${scene}-${playCount}`} className="dm-slide-next bg-[#FFFFFF]">
          {scene === "collect" ? (
            <SceneCollect />
          ) : scene === "plan" ? (
            <ScenePlan />
          ) : scene === "write" ? (
            <SceneWrite />
          ) : (
            <SceneSync />
          )}
        </div>
      </div>
    </div>
  );
}
