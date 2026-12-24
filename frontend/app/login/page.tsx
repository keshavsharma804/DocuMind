"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { DocuMindMark, UiIcon } from "@/components/ui-icons";
import { apiFetch, AuthUser } from "@/lib/api";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const expired = searchParams.get("expired") === "1";
  const nextPath = searchParams.get("next");
  const safeNext = nextPath && nextPath.startsWith("/") && !nextPath.startsWith("//") ? nextPath : "/projects";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<{ email?: string; password?: string }>({});

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const errs: { email?: string; password?: string } = {};
    if (!email.trim() || !email.includes("@")) {
      errs.email = "Enter a valid email address.";
    }
    if (!password) {
      errs.password = "Enter your password.";
    }
    setFieldErrors(errs);
    if (Object.keys(errs).length > 0) return;

    setSubmitting(true);
    setError(null);
    const res = await apiFetch<{ user: AuthUser; csrf_token: string }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: email.trim(), password }),
    });
    setSubmitting(false);

    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    router.push(safeNext);
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[var(--paper)] px-4 py-12 text-[var(--ink)]">
      <div className="w-full max-w-[400px]">
        <div className="mb-8 text-center">
          <Link href="/" className="inline-flex items-center gap-2 text-[#141414]">
            <DocuMindMark size={26} />
            <span className="text-[18px] font-semibold tracking-[-0.02em]">DocuMind</span>
          </Link>
          <h1 className="mt-6 text-[28px] font-semibold tracking-[-0.03em] text-[#141414]">
            Welcome back
          </h1>
          <p className="mt-1.5 text-[14.5px] text-[#666666]">
            Sign in to access your projects and docs.
          </p>
        </div>

        <div className="rounded-[24px] border border-[#EAEAEA] bg-[#FFFFFF] p-6 sm:p-8">
          {expired && (
            <div
              role="status"
              className="mb-4 rounded-lg border border-[#E9D4B5] bg-[var(--warn-bg)] px-3.5 py-2.5 text-sm text-[var(--warn)]"
            >
              Your session expired. Sign in again to continue.
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="mb-4 rounded-lg border border-[#E7C7C2] bg-[var(--danger-bg)] px-3.5 py-2.5 text-sm text-[var(--danger)]"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            <div>
              <label htmlFor="login-email" className="mb-1.5 block text-sm font-medium text-[var(--ink)]">
                Email address
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-invalid={Boolean(fieldErrors.email)}
                aria-describedby={fieldErrors.email ? "login-email-error" : undefined}
                placeholder="you@company.com"
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-3.5 py-2.5 text-sm text-[var(--ink)] placeholder:text-[var(--ink-soft)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
              />
              {fieldErrors.email && (
                <p id="login-email-error" className="mt-1.5 text-xs text-[var(--danger)]">
                  {fieldErrors.email}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="login-password" className="mb-1.5 block text-sm font-medium text-[var(--ink)]">
                Password
              </label>
              <div className="relative">
                <input
                  id="login-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={fieldErrors.password ? "login-password-error" : undefined}
                  placeholder="Enter your password"
                  className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] py-2.5 pr-10 pl-3.5 text-sm text-[var(--ink)] placeholder:text-[var(--ink-soft)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute top-1/2 right-2.5 inline-flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded text-[var(--ink-muted)] hover:bg-[var(--paper-warm)] hover:text-[var(--ink)]"
                >
                  <UiIcon name={showPassword ? "eye-off" : "eye"} size={16} />
                </button>
              </div>
              {fieldErrors.password && (
                <p id="login-password-error" className="mt-1.5 text-xs text-[var(--danger)]">
                  {fieldErrors.password}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="mt-2 h-11 w-full rounded-full bg-[#141414] px-4 text-[14.5px] font-medium text-[#FFFFFF] transition-colors hover:bg-[#2C2C2C] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? "Signing in…" : "Sign in"}
            </button>
          </form>
        </div>

        <p className="mt-6 text-center text-sm text-[var(--ink-muted)]">
          New to DocuMind?{" "}
          <Link href="/register" className="font-semibold text-[var(--accent)] hover:underline">
            Create an account
          </Link>
        </p>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[var(--paper)]" />}>
      <LoginForm />
    </Suspense>
  );
}
