"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ProductTourModal } from "@/components/product-tour-modal";
import { DocuMindMark, IconName, UiIcon } from "@/components/ui-icons";
import { apiFetch, AuthUser, isTourCompleted, setTourCompleted } from "@/lib/api";

interface Breadcrumb {
  label: string;
  href?: string;
}

interface AppShellProps {
  title: string;
  breadcrumbs?: Breadcrumb[];
  headerActions?: React.ReactNode;
  children: React.ReactNode;
  /** Automatically open product tour if this authenticated user has not completed/skipped it. */
  autoShowTour?: boolean;
  onUserLoaded?: (user: AuthUser | null) => void;
  /** When true, unauthenticated users are redirected to /login. */
  requireAuth?: boolean;
  /** Optional full-bleed layout for the 3-panel document workspace. */
  fullWidth?: boolean;
}

const NAV_ITEMS: { label: string; href: string; icon: IconName }[] = [
  { label: "Projects", href: "/projects", icon: "folder" },
  { label: "Intelligence", href: "/intelligence", icon: "layers" },
  { label: "Settings", href: "/settings", icon: "settings" },
];

export function AppShell({
  title,
  breadcrumbs,
  headerActions,
  children,
  autoShowTour = false,
  onUserLoaded,
  requireAuth = true,
  fullWidth = false,
}: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiFetch<AuthUser>("/api/v1/auth/me").then((res) => {
      if (cancelled) return;
      if (res.ok) {
        setUser(res.data);
        onUserLoaded?.(res.data);
        if (autoShowTour && !isTourCompleted(res.data.user_id)) {
          setTourOpen(true);
        }
      } else {
        setUser(null);
        onUserLoaded?.(null);
        if (requireAuth && res.status === 401) {
          const next = encodeURIComponent(pathname || "/projects");
          router.replace(`/login?expired=1&next=${next}`);
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, [autoShowTour, onUserLoaded, pathname, requireAuth, router]);

  const handleSignOut = useCallback(async () => {
    await apiFetch("/api/v1/auth/logout", { method: "POST" });
    setUser(null);
    router.push("/login");
  }, [router]);

  const closeTour = useCallback(() => {
    if (user) setTourCompleted(user.user_id, true);
    setTourOpen(false);
  }, [user]);

  const isNavActive = (href: string) =>
    pathname === href || (href === "/projects" && pathname.startsWith("/projects/"));

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[var(--sidebar-bg)] text-[var(--ink)]">
      <div className="flex h-14 items-center justify-between border-b border-[var(--line)] px-4">
        <Link href="/projects" className="flex items-center gap-2.5" onClick={() => setMobileMenuOpen(false)}>
          <DocuMindMark size={22} />
          <span className="text-[16px] font-semibold tracking-[-0.02em] text-[var(--ink)]">
            DocuMind
          </span>
        </Link>
        <button
          type="button"
          onClick={() => setMobileMenuOpen(false)}
          aria-label="Close navigation menu"
          className="inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--ink-muted)] hover:bg-white md:hidden"
        >
          <UiIcon name="close" size={17} />
        </button>
      </div>

      <nav aria-label="Main navigation" className="flex-1 space-y-1 px-3 py-4">
        {NAV_ITEMS.map((item) => {
          const active = isNavActive(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setMobileMenuOpen(false)}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                active
                  ? "bg-[var(--white)] text-[var(--accent)] shadow-[var(--shadow-xs)] ring-1 ring-[var(--line)]"
                  : "text-[var(--ink-muted)] hover:bg-[var(--white)]/70 hover:text-[var(--ink)]"
              }`}
            >
              <UiIcon name={item.icon} size={17} />
              <span>{item.label}</span>
            </Link>
          );
        })}

        <div className="pt-4">
          <button
            type="button"
            onClick={() => {
              setMobileMenuOpen(false);
              setTourOpen(true);
            }}
            className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-[var(--ink-muted)] transition hover:bg-[var(--white)]/70 hover:text-[var(--ink)]"
          >
            <UiIcon name="help" size={17} />
            <span>Product tour</span>
          </button>
        </div>
      </nav>

      <div className="border-t border-[var(--line)] p-3">
        {user ? (
          <div className="rounded-lg border border-[var(--line)] bg-[var(--white)] p-3">
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-[var(--ink)]">{user.display_name}</p>
              <p className="truncate text-xs text-[var(--ink-soft)]">{user.email}</p>
            </div>
            <button
              type="button"
              onClick={handleSignOut}
              className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-md border border-[var(--line)] bg-[var(--paper)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink-muted)] hover:bg-[var(--paper-warm)] hover:text-[var(--ink)]"
            >
              <UiIcon name="logout" size={14} />
              Sign out
            </button>
          </div>
        ) : (
          <Link
            href="/login"
            className="flex w-full items-center justify-center rounded-lg bg-[var(--accent)] px-3 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)]"
          >
            Sign in
          </Link>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[var(--paper)] text-[var(--ink)]">
      {/* Desktop sidebar */}
      <aside className="hidden w-[232px] shrink-0 border-r border-[var(--line)] md:sticky md:top-0 md:block md:h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div className="w-[260px] max-w-[82vw] border-r border-[var(--line)] shadow-xl">
            {sidebarContent}
          </div>
          <button
            type="button"
            aria-label="Close navigation overlay"
            onClick={() => setMobileMenuOpen(false)}
            className="flex-1 bg-[#1F211D]/25"
          />
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center justify-between gap-3 border-b border-[var(--line)] bg-[var(--paper)]/95 px-4 py-2 backdrop-blur-sm sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[var(--line)] bg-[var(--white)] text-[var(--ink)] md:hidden"
            >
              <UiIcon name="menu" size={16} />
            </button>

            <div className="min-w-0">
              {breadcrumbs && breadcrumbs.length > 0 && (
                <nav aria-label="Breadcrumb" className="mb-0.5 flex flex-wrap items-center gap-1 text-xs text-[var(--ink-soft)]">
                  {breadcrumbs.map((crumb, idx) => (
                    <span key={`${crumb.label}-${idx}`} className="inline-flex items-center gap-1">
                      {idx > 0 && <UiIcon name="chevron-right" size={12} />}
                      {crumb.href ? (
                        <Link href={crumb.href} className="hover:text-[var(--accent)]">
                          {crumb.label}
                        </Link>
                      ) : (
                        <span className="truncate font-medium text-[var(--ink-muted)]">{crumb.label}</span>
                      )}
                    </span>
                  ))}
                </nav>
              )}
              <h1 className="truncate text-base font-semibold tracking-tight text-[var(--ink)] sm:text-[17px]">
                {title}
              </h1>
            </div>
          </div>

          {headerActions && <div className="flex flex-wrap items-center gap-2">{headerActions}</div>}
        </header>

        <main className={fullWidth ? "flex-1" : "mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8"}>
          {children}
        </main>
      </div>

      <ProductTourModal open={tourOpen} onComplete={closeTour} onSkip={closeTour} />
    </div>
  );
}
