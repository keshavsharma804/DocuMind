"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/icons";

type Check = "ok" | "unavailable" | "unknown";
type Status = { checks: { backend: Check; postgres: Check; redis: Check } };

async function loadStatus(signal?: AbortSignal): Promise<Status> {
  try {
    const response = await fetch("/api/status", { cache: "no-store", signal });
    return await response.json();
  } catch {
    return { checks: { backend: "unavailable", postgres: "unknown", redis: "unknown" } };
  }
}

export function ServiceStatus() {
  const [status, setStatus] = useState<Status | null>(null);
  const [loading, setLoading] = useState(true);

  async function refresh() {
    setLoading(true);
    setStatus(await loadStatus());
    setLoading(false);
  }

  useEffect(() => {
    const controller = new AbortController();
    void loadStatus(controller.signal).then((result) => {
      if (!controller.signal.aborted) {
        setStatus(result);
        setLoading(false);
      }
    });
    return () => controller.abort();
  }, []);

  return (
    <section id="system-status" className="status-panel" aria-labelledby="status-title">
      <div className="section-heading status-heading">
        <div>
          <p className="section-kicker">Infrastructure</p>
          <h2 id="status-title">System status</h2>
          <p>Live checks from your local environment.</p>
        </div>
        <button className="text-button" onClick={() => void refresh()} disabled={loading}>
          <Icon name="refresh" size={13} />
          {loading ? "Checking…" : "Refresh status"}
        </button>
      </div>

      <div className="service-grid" aria-live="polite" aria-busy={loading}>
        {([
          ["backend", "Application API", "FastAPI"],
          ["postgres", "Database", "PostgreSQL 16"],
          ["redis", "Background infrastructure", "Redis"],
        ] as const).map(([key, name, detail]) => {
          const state = status?.checks[key];
          const label = loading ? "Checking" : state === "ok" ? "Connected" : state === "unavailable" ? "Unavailable" : "Not checked";
          const tone = !loading && state === "ok" ? "online" : !loading && state === "unavailable" ? "offline" : "";
          return (
            <div className={`service ${tone}`} key={key}>
              <div className="service-top">
                <span className={`status-dot ${tone}`} />
                <span className="service-state">{label}</span>
              </div>
              <h3>{name}</h3>
              <p>{detail}</p>
            </div>
          );
        })}
      </div>

      {!loading && status?.checks.backend !== "ok" && (
        <p className="status-help">The API is unreachable. Start the backend and refresh the status.</p>
      )}
      {!loading && status?.checks.backend === "ok" && (status.checks.postgres !== "ok" || status.checks.redis !== "ok") && (
        <p className="status-help">A dependency is unavailable. Check your Docker services and refresh.</p>
      )}
    </section>
  );
}
