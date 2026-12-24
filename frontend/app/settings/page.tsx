"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { ProductTourModal } from "@/components/product-tour-modal";
import { apiFetch, AuthUser, setTourCompleted } from "@/lib/api";

export default function SettingsPage() {
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [tourOpen, setTourOpen] = useState(false);

  const handleSignOut = async () => {
    await apiFetch("/api/v1/auth/logout", { method: "POST" });
    router.push("/login");
  };

  return (
    <AppShell title="Settings" onUserLoaded={setUser}>
      <div className="max-w-2xl space-y-6">
        <section className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-6">
          <h2 className="text-base font-semibold text-[var(--ink)]">Account</h2>
          {user ? (
            <dl className="mt-4 space-y-3 text-sm">
              <div className="flex flex-wrap justify-between gap-2 border-b border-[var(--line-light)] pb-2.5">
                <dt className="text-[var(--ink-muted)]">Name</dt>
                <dd className="font-medium text-[var(--ink)]">{user.display_name}</dd>
              </div>
              <div className="flex flex-wrap justify-between gap-2 border-b border-[var(--line-light)] pb-2.5">
                <dt className="text-[var(--ink-muted)]">Email</dt>
                <dd className="font-mono-tech text-[var(--ink)]">{user.email}</dd>
              </div>
              <div className="flex flex-wrap justify-between gap-2">
                <dt className="text-[var(--ink-muted)]">Workspace ID</dt>
                <dd className="font-mono-tech text-xs text-[var(--ink-soft)]">{user.user_id}</dd>
              </div>
            </dl>
          ) : (
            <p className="mt-2 text-sm text-[var(--ink-muted)]">Loading account details…</p>
          )}
          <div className="mt-5">
            <button
              type="button"
              onClick={handleSignOut}
              className="rounded-lg border border-[var(--line)] bg-[var(--paper)] px-4 py-2 text-sm font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
            >
              Sign out
            </button>
          </div>
        </section>

        <section className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-6">
          <h2 className="text-base font-semibold text-[var(--ink)]">Onboarding</h2>
          <p className="mt-1.5 text-sm text-[var(--ink-muted)]">
            Replay the interactive four-step walkthrough covering sources, planning, rich-text
            editing, and consistency analysis.
          </p>
          <button
            type="button"
            onClick={() => {
              if (user) setTourCompleted(user.user_id, false);
              setTourOpen(true);
            }}
            className="mt-4 rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)]"
          >
            Restart product tour
          </button>
        </section>

        <section className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-6">
          <h2 className="text-base font-semibold text-[var(--ink)]">Appearance</h2>
          <p className="mt-1.5 text-sm text-[var(--ink-muted)]">
            DocuMind uses a focused light editorial palette designed for reading and reviewing
            long-form technical documentation.
          </p>
        </section>
      </div>

      <ProductTourModal
        open={tourOpen}
        onComplete={() => {
          if (user) setTourCompleted(user.user_id, true);
          setTourOpen(false);
        }}
        onSkip={() => {
          if (user) setTourCompleted(user.user_id, true);
          setTourOpen(false);
        }}
      />
    </AppShell>
  );
}
