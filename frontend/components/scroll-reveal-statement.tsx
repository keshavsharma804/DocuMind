"use client";

import { useEffect, useRef, useState } from "react";
import { KnowledgePipelineDemo } from "@/components/knowledge-pipeline-demo";

const HEADLINE_WORDS = "Writing took hours. Keeping files in sync took longer.".split(" ");

/**
 * Clean centered pure-Inter scroll-linked statement on pure white canvas:
 * words transition from soft grey to crisp #141414 on scroll down and reverse on scroll up.
 */
export function ScrollRevealStatement() {
  const sectionRef = useRef<HTMLElement>(null);
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    const update = () => {
      const el = sectionRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      const vh = window.innerHeight || 800;
      const start = vh * 0.85;
      const end = vh * 0.28;
      const raw = (start - rect.top) / (start - end);
      setProgress(Math.max(0, Math.min(1, raw)));
    };

    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update, { passive: true });
    return () => {
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);

  const litWords = Math.round(progress * HEADLINE_WORDS.length);

  return (
    <section
      ref={sectionRef}
      className="mx-auto max-w-[1180px] py-20 text-center sm:py-28"
    >
      <h2 className="mx-auto max-w-[920px] text-[32px] leading-[1.1] font-semibold tracking-[-0.032em] sm:text-[48px] lg:text-[54px]">
        {HEADLINE_WORDS.map((word, idx) => (
          <span
            key={idx}
            className={`mr-[0.24em] inline-block transition-colors duration-300 ${
              idx < litWords ? "text-[#141414]" : "text-[#D0D0D0]"
            }`}
          >
            {word}
          </span>
        ))}
      </h2>

      <p className="mx-auto mt-5 max-w-[600px] text-[16px] leading-[1.55] font-normal text-[#666666] sm:text-[17.5px]">
        Everyone has that messy folder of old PDFs, notes, and drafts — and never one clean
        version they can trust.
      </p>

      <KnowledgePipelineDemo />
    </section>
  );
}
