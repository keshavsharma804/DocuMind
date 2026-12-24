"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ProductDemoStage } from "@/components/product-demo-stage";
import { ProductFeaturesGrid } from "@/components/product-features-grid";
import { ProductTourModal } from "@/components/product-tour-modal";
import { ScrollRevealStatement } from "@/components/scroll-reveal-statement";
import { DocuMindMark, UiIcon } from "@/components/ui-icons";
import { apiFetch, AuthUser } from "@/lib/api";

const CYCLING_WORDS = ["proposals", "reports", "summaries", "handbooks", "guides"];
const PUBLIC_TOUR_KEY = "documind:public_tour_seen";

function hasSeenPublicTour(): boolean {
  try {
    return window.localStorage.getItem(PUBLIC_TOUR_KEY) === "1";
  } catch {
    return true;
  }
}

function markPublicTourSeen() {
  try {
    window.localStorage.setItem(PUBLIC_TOUR_KEY, "1");
  } catch {
    // storage optional
  }
}

export default function HomePage() {
  const router = useRouter();
  const [scrolled, setScrolled] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [wordIndex, setWordIndex] = useState(0);

  // Redirect signed-in users straight to workspace; auto-start tour on first visit otherwise
  useEffect(() => {
    let cancelled = false;
    apiFetch<AuthUser>("/api/v1/auth/me").then((res) => {
      if (cancelled) return;
      if (res.ok) {
        router.replace("/projects");
      } else if (!hasSeenPublicTour()) {
        setTourOpen(true);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [router]);

  // Smooth navbar border on scroll
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // Subtle animated cycling word in hero copy
  useEffect(() => {
    const id = window.setInterval(() => {
      setWordIndex((curr) => (curr + 1) % CYCLING_WORDS.length);
    }, 2600);
    return () => clearInterval(id);
  }, []);

  const closeTour = () => {
    markPublicTourSeen();
    setTourOpen(false);
  };

  return (
    <div className="min-h-screen bg-[#FFFFFF] text-[#141414]">
      {/* Minimal single-row sticky navigation */}
      <header
        className={`sticky top-0 z-30 bg-[#FFFFFF]/92 backdrop-blur-md transition-colors ${
          scrolled ? "border-b border-[#EBEBEB]" : "border-b border-transparent"
        }`}
      >
        <div className="mx-auto flex h-[68px] max-w-[1280px] items-center justify-between px-5 sm:px-10">
          <div className="flex items-center gap-7">
            <Link href="/" className="flex items-center gap-2 text-[#141414]">
              <DocuMindMark size={24} />
              <span className="text-[16px] font-semibold tracking-[-0.02em]">DocuMind</span>
            </Link>
            <nav aria-label="Primary" className="hidden items-center gap-6 text-[14px] font-medium text-[#141414] md:flex">
              <a href="#workflow" className="transition-colors hover:text-[#666666]">
                How it works
              </a>
              <a href="#features" className="transition-colors hover:text-[#666666]">
                Why DocuMind
              </a>
              <button
                type="button"
                onClick={() => setTourOpen(true)}
                className="transition-colors hover:text-[#666666]"
              >
                Tour
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="rounded-full px-3.5 py-2 text-[14px] font-medium text-[#141414] transition-colors hover:bg-[#F3F3F3]"
            >
              Log in
            </Link>
            <Link
              href="/register"
              className="rounded-full bg-[#141414] px-4.5 py-2 text-[14px] font-medium text-[#FFFFFF] transition-colors hover:bg-[#2C2C2C]"
            >
              Get started
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1280px] px-5 sm:px-10">
        {/* Universal animated hero */}
        <section className="mx-auto max-w-[780px] pt-14 pb-12 text-center sm:pt-20 sm:pb-14">
          <h1
            className="dm-rise text-[32px] leading-[1.1] font-semibold tracking-[-0.032em] text-[#141414] sm:text-[48px] sm:leading-[1.08] lg:text-[58px]"
            style={{ animationDelay: "40ms" }}
          >
            Turn scattered{" "}
            <span
              aria-hidden="true"
              className="dm-float mx-0.5 inline-flex h-[0.68em] w-[0.68em] -translate-y-[0.04em] items-center justify-center rounded-[22%] bg-[#141414] text-[#FFFFFF] align-middle sm:mx-1"
            >
              <UiIcon name="file" size={20} className="h-[52%] w-[52%]" />
            </span>{" "}
            notes
            <br className="hidden sm:inline" />{" "}
            into clear{" "}
            <span
              aria-hidden="true"
              className="dm-float-delayed mx-0.5 inline-flex h-[0.68em] w-[0.68em] -translate-y-[0.04em] items-center justify-center rounded-[22%] bg-[#D96543] text-[#FFFFFF] align-middle sm:mx-1"
            >
              <UiIcon name="layers" size={20} className="h-[52%] w-[52%]" />
            </span>{" "}
            docs
            <br className="hidden sm:inline" />{" "}
            everyone{" "}
            <span
              aria-hidden="true"
              className="dm-float mx-0.5 inline-flex h-[0.68em] w-[0.68em] -translate-y-[0.04em] items-center justify-center rounded-full bg-[#0E7047] text-[#FFFFFF] align-middle shadow-[0_4px_12px_-4px_rgba(14,112,71,0.5)] ring-[2px] ring-[#ECFDF3] sm:mx-1"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="3.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="h-[52%] w-[52%]"
              >
                <path d="m5 12.5 4.5 4.5L19 7.5" />
              </svg>
            </span>{" "}
            can trust.
          </h1>

          <p
            className="dm-rise mx-auto mt-6 max-w-[560px] text-[15.5px] leading-[1.6] font-normal text-[#666666] sm:text-[17px]"
            style={{ animationDelay: "140ms" }}
          >
            Bring your notes, research, and files together to create structured, source-backed{" "}
            <span
              key={CYCLING_WORDS[wordIndex]}
              className="dm-word-swap inline-block font-medium text-[#141414]"
            >
              {CYCLING_WORDS[wordIndex]}
            </span>{" "}
            — and keep them up to date as things change.
          </p>

          <div
            className="dm-rise mt-8 flex flex-wrap items-center justify-center gap-3"
            style={{ animationDelay: "240ms" }}
          >
            <Link
              href="/register"
              className="inline-flex h-11 items-center rounded-full bg-[#141414] px-6 text-[14.5px] font-medium text-[#FFFFFF] transition-transform hover:bg-[#2C2C2C] active:scale-[0.98]"
            >
              Get started free
            </Link>
            <button
              type="button"
              onClick={() => setTourOpen(true)}
              className="inline-flex h-11 items-center gap-1.5 rounded-full bg-[#F3F3F3] px-5.5 text-[14.5px] font-medium text-[#141414] transition-colors hover:bg-[#E8E8E8]"
            >
              Watch tour
              <UiIcon name="arrow-right" size={15} />
            </button>
          </div>
        </section>

        {/* Video-like animated product walkthrough stage */}
        <section
          id="workflow"
          aria-label="How DocuMind works"
          className="dm-rise pb-20 sm:pb-28"
          style={{ animationDelay: "320ms" }}
        >
          <ProductDemoStage pausedExternal={tourOpen} />
        </section>

        {/* Scroll-linked word-by-word bold/unbold statement */}
        <ScrollRevealStatement />

        {/* Full 6-feature real product showcase */}
        <ProductFeaturesGrid />
      </main>

      <footer className="border-t border-[#EBEBEB]">
        <div className="mx-auto flex max-w-[1280px] flex-wrap items-center justify-between gap-4 px-5 py-7 text-[13px] text-[#737373] sm:px-10">
          <div className="flex items-center gap-2 text-[#141414]">
            <DocuMindMark size={18} />
            <span className="font-medium">DocuMind</span>
          </div>
          <p>Clear, connected documents for every team.</p>
        </div>
      </footer>

      <ProductTourModal
        open={tourOpen}
        onComplete={closeTour}
        onSkip={closeTour}
      />
    </div>
  );
}
