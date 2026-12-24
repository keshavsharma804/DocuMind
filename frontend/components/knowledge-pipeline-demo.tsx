"use client";

import { useEffect, useState } from "react";
import { UiIcon } from "@/components/ui-icons";

const SOURCES = [
  { name: "Project brief.pdf", kind: "PDF document" },
  { name: "Requirements.xlsx", kind: "Spreadsheet" },
  { name: "Reference website", kind: "Web source" },
  { name: "Product walkthrough", kind: "Video transcript" },
];

const STEPS = [
  "Extracting information",
  "Connecting related concepts",
  "Preserving source evidence",
];

const LOOP_MS = 12000;

/**
 * 12-second looping product lifecycle demo:
 * Scattered information -> Connected knowledge -> Finished document.
 */
export function KnowledgePipelineDemo() {
  // Phase timeline (0..5):
  // 0 = Sources arrive, 1 = Scan sweep, 2 = Extracting, 3 = Connected, 4 = Doc forms, 5 = Export ready
  const [phase, setPhase] = useState(0);
  const [cycle, setCycle] = useState(0);

  useEffect(() => {
    const timers = [
      window.setTimeout(() => setPhase(1), 1600),
      window.setTimeout(() => setPhase(2), 3400),
      window.setTimeout(() => setPhase(3), 5600),
      window.setTimeout(() => setPhase(4), 7600),
      window.setTimeout(() => setPhase(5), 9600),
      window.setTimeout(() => {
        setPhase(0);
        setCycle((c) => c + 1);
      }, LOOP_MS),
    ];
    return () => timers.forEach(clearTimeout);
  }, [cycle]);

  const scanning = phase === 1 || phase === 2;
  const col2Active = phase >= 2;
  const col3Active = phase >= 4;

  return (
    <div className="mt-14 text-left sm:mt-16">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono-tech text-[11px] font-medium tracking-[0.04em] text-[#8A8A8A] uppercase">
            Watch knowledge take shape
          </p>
          <h3 className="mt-1 text-[22px] font-semibold tracking-[-0.025em] text-[#141414] sm:text-[26px]">
            From scattered information to structured knowledge.
          </h3>
        </div>
        <span className="text-[12px] text-[#8A8A8A]">
          Illustrative demonstration, not live processing.
        </span>
      </div>

      {/* 3-stage pipeline container matching our clean light aesthetic */}
      <div className="rounded-[26px] border border-[#EAEAEA] bg-[#FAFAFA] p-4 sm:p-6">
        <div className="grid grid-cols-1 items-stretch gap-4 lg:grid-cols-[1fr_auto_1fr_auto_1fr]">
          {/* Column 01 — Bring everything together */}
          <div className="relative flex flex-col overflow-hidden rounded-[18px] border border-[#EAEAEA] bg-[#FFFFFF] p-4 sm:p-5">
            {scanning && (
              <div
                aria-hidden="true"
                className="dm-scan-line pointer-events-none absolute inset-x-3 z-10 h-[2px] rounded-full bg-[#0E7047]/70 shadow-[0_0_12px_rgba(14,112,71,0.45)]"
              />
            )}

            <div className="mb-3.5 flex items-center justify-between">
              <span className="font-mono-tech text-[11px] font-medium text-[#8A8A8A]">01</span>
              <span className="rounded-full bg-[#F3F3F3] px-2.5 py-0.5 text-[11px] font-medium text-[#525252]">
                Sources
              </span>
            </div>
            <p className="mb-3 text-[14px] font-semibold text-[#141414]">
              Bring everything together
            </p>

            <div className="space-y-2">
              {SOURCES.map((src, i) => {
                const shown = phase >= 0;
                const scanned = phase >= 2;
                return (
                  <div
                    key={src.name}
                    style={{ transitionDelay: `${i * 120}ms` }}
                    className={`flex items-center justify-between rounded-xl px-3 py-2.5 transition-all duration-500 ${
                      shown ? "translate-y-0 opacity-100" : "translate-y-2 opacity-0"
                    } ${scanned ? "bg-[#F5FAF7]" : "bg-[#F6F6F6]"}`}
                  >
                    <div className="min-w-0">
                      <p className="truncate text-[12.5px] font-medium text-[#141414]">
                        {src.name}
                      </p>
                      <p className="text-[11px] text-[#737373]">{src.kind}</p>
                    </div>
                    <span
                      className={`h-2 w-2 shrink-0 rounded-full transition-colors duration-300 ${
                        scanned ? "bg-[#0E7047]" : "bg-[#D4D4D4]"
                      }`}
                    />
                  </div>
                );
              })}
            </div>
          </div>

          {/* Connector 1 -> 2 */}
          <div className="hidden items-center justify-center lg:flex">
            <span
              className={`flex h-8 w-8 items-center justify-center rounded-full border transition-all duration-500 ${
                col2Active
                  ? "border-[#0E7047] bg-[#0E7047] text-white"
                  : "border-[#E5E5E5] bg-[#FFFFFF] text-[#8A8A8A]"
              }`}
            >
              <UiIcon name="arrow-right" size={14} />
            </span>
          </div>

          {/* Column 02 — Extract and connect knowledge */}
          <div className="flex flex-col rounded-[18px] border border-[#EAEAEA] bg-[#FFFFFF] p-4 sm:p-5">
            <div className="mb-3.5 flex items-center justify-between">
              <span className="font-mono-tech text-[11px] font-medium text-[#8A8A8A]">02</span>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  col2Active ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#F3F3F3] text-[#737373]"
                }`}
              >
                {phase >= 3 ? "Connected" : col2Active ? "Processing" : "Waiting"}
              </span>
            </div>
            <p className="mb-3 text-[14px] font-semibold text-[#141414]">
              Extract and connect knowledge
            </p>

            <div className="space-y-2">
              {STEPS.map((label, i) => {
                const done = phase >= i + 2;
                return (
                  <div
                    key={label}
                    className={`flex items-center justify-between rounded-xl px-3 py-2.5 text-[12.5px] transition-all duration-400 ${
                      done
                        ? "bg-[#ECFDF3] font-medium text-[#0E7047]"
                        : "bg-[#F6F6F6] text-[#8A8A8A]"
                    }`}
                  >
                    <span>{label}</span>
                    <span className="text-[11px]">{done ? "✓" : "…"}</span>
                  </div>
                );
              })}
            </div>

            {/* Subtle connected evidence nodes */}
            <div
              className={`mt-auto flex items-center justify-between gap-1.5 pt-4 transition-opacity duration-500 ${
                phase >= 3 ? "opacity-100" : "opacity-35"
              }`}
            >
              {["Brief", "Scope", "Video", "Web"].map((node, i) => (
                <div key={node} className="flex flex-1 items-center">
                  <span
                    className={`flex h-7 w-full items-center justify-center rounded-lg text-[10.5px] font-semibold transition-colors ${
                      phase >= 3 ? "bg-[#141414] text-white" : "bg-[#F3F3F3] text-[#8A8A8A]"
                    }`}
                  >
                    {node}
                  </span>
                  {i < 3 && <span className="mx-0.5 h-[1.5px] w-2 shrink-0 bg-[#D4D4D4]" />}
                </div>
              ))}
            </div>
          </div>

          {/* Connector 2 -> 3 */}
          <div className="hidden items-center justify-center lg:flex">
            <span
              className={`flex h-8 w-8 items-center justify-center rounded-full border transition-all duration-500 ${
                col3Active
                  ? "border-[#0E7047] bg-[#0E7047] text-white"
                  : "border-[#E5E5E5] bg-[#FFFFFF] text-[#8A8A8A]"
              }`}
            >
              <UiIcon name="arrow-right" size={14} />
            </span>
          </div>

          {/* Column 03 — Create something useful */}
          <div className="flex flex-col rounded-[18px] border border-[#EAEAEA] bg-[#FFFFFF] p-4 sm:p-5">
            <div className="mb-3.5 flex items-center justify-between">
              <span className="font-mono-tech text-[11px] font-medium text-[#8A8A8A]">03</span>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                  col3Active ? "bg-[#ECFDF3] text-[#0E7047]" : "bg-[#F3F3F3] text-[#737373]"
                }`}
              >
                {phase >= 5 ? "Ready" : col3Active ? "Building" : "Waiting"}
              </span>
            </div>
            <p className="mb-3 text-[14px] font-semibold text-[#141414]">
              Create something useful
            </p>

            <div
              className={`flex-1 rounded-xl border border-[#F0F0F0] bg-[#FAFAFA] p-3.5 transition-all duration-500 ${
                col3Active ? "opacity-100 translate-y-0" : "opacity-45 translate-y-1"
              }`}
            >
              <p className="text-[13.5px] font-semibold text-[#141414]">Project Documentation</p>
              <p className="mt-0.5 text-[11px] text-[#737373]">
                Structured sections · Sources · Evidence
              </p>

              <div className="mt-3 space-y-1.5">
                {["1. Overview", "2. Key findings", "3. Plan & next steps"].map((sec) => (
                  <div
                    key={sec}
                    className={`flex items-center justify-between rounded-lg bg-[#FFFFFF] px-2.5 py-1.5 text-[11.5px] transition-colors ${
                      col3Active ? "text-[#141414] font-medium" : "text-[#A3A3A3]"
                    }`}
                  >
                    <span>{sec}</span>
                    {col3Active && <span className="h-1.5 w-1.5 rounded-full bg-[#0E7047]" />}
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[11px] text-[#8A8A8A]">Export</span>
              {["PDF", "DOCX", "Markdown"].map((fmt) => (
                <span
                  key={fmt}
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-all duration-300 ${
                    phase >= 5
                      ? "bg-[#141414] text-white"
                      : "bg-[#F3F3F3] text-[#737373]"
                  }`}
                >
                  {fmt}
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* Continuous thin loop bar */}
        <div className="mt-4 h-[2px] w-full overflow-hidden rounded-full bg-[#E8E8E8]">
          <div
            key={cycle}
            className="dm-progress-bar h-full w-full bg-[#0E7047]"
            style={{ animationDuration: `${LOOP_MS}ms` }}
          />
        </div>
      </div>
    </div>
  );
}
