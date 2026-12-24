"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { DocuMindMark, UiIcon } from "@/components/ui-icons";
import { apiFetch, AuthUser } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<{
    displayName?: string;
    email?: string;
    password?: string;
  }>({});

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const errs: typeof fieldErrors = {};
    if (!displayName.trim()) {
      errs.displayName = "Enter your full name.";
    }
    if (!email.trim() || !email.includes("@")) {
      errs.email = "Enter a valid email address.";
    }
    if (password.length < 10) {
      errs.password = "Use at least 10 characters for your password.";
    }
    setFieldErrors(errs);
    if (Object.keys(errs).length > 0) return;

    setSubmitting(true);
    setError(null);
    const res = await apiFetch<{ user: AuthUser; csrf_token: string }>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({
        display_name: displayName.trim(),
        email: email.trim(),
        password,
      }),
    });
    setSubmitting(false);

    if (!res.ok) {
      setError(res.error.message);
      return;
    }
    router.push("/projects");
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
            Create your account
          </h1>
          <p className="mt-1.5 text-[14.5px] text-[#666666]">
            Start organizing sources and generating synced docs.
          </p>
        </div>

        <div className="rounded-[24px] border border-[#EAEAEA] bg-[#FFFFFF] p-6 sm:p-8">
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
              <label htmlFor="register-name" className="mb-1.5 block text-sm font-medium text-[var(--ink)]">
                Full name
              </label>
              <input
                id="register-name"
                type="text"
                autoComplete="name"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                aria-invalid={Boolean(fieldErrors.displayName)}
                aria-describedby={fieldErrors.displayName ? "register-name-error" : undefined}
                placeholder="Alex Rivera"
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-3.5 py-2.5 text-sm text-[var(--ink)] placeholder:text-[var(--ink-soft)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
              />
              {fieldErrors.displayName && (
                <p id="register-name-error" className="mt-1.5 text-xs text-[var(--danger)]">
                  {fieldErrors.displayName}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="register-email" className="mb-1.5 block text-sm font-medium text-[var(--ink)]">
                Email address
              </label>
              <input
                id="register-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-invalid={Boolean(fieldErrors.email)}
                aria-describedby={fieldErrors.email ? "register-email-error" : undefined}
                placeholder="you@company.com"
                className="w-full rounded-lg border border-[var(--line)] bg-[var(--white)] px-3.5 py-2.5 text-sm text-[var(--ink)] placeholder:text-[var(--ink-soft)] focus:border-[var(--accent)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]/15"
              />
              {fieldErrors.email && (
                <p id="register-email-error" className="mt-1.5 text-xs text-[var(--danger)]">
                  {fieldErrors.email}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="register-password" className="mb-1.5 block text-sm font-medium text-[var(--ink)]">
                Password
              </label>
              <div className="relative">
                <input
                  id="register-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby="register-password-help"
                  placeholder="At least 10 characters"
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
              <p
                id="register-password-help"
                className={`mt-1.5 text-xs ${fieldErrors.password ? "text-[var(--danger)]" : "text-[var(--ink-soft)]"}`}
              >
                {fieldErrors.password ?? "Use at least 10 characters. Passwords are hashed with Argon2id."}
              </p>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="mt-2 h-11 w-full rounded-full bg-[#141414] px-4 text-[14.5px] font-medium text-[#FFFFFF] transition-colors hover:bg-[#2C2C2C] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? "Creating account…" : "Create account"}
            </button>
          </form>
        </div>

        <p className="mt-6 text-center text-sm text-[var(--ink-muted)]">
          Already have an account?{" "}
          <Link href="/login" className="font-semibold text-[var(--accent)] hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
