import { useEffect, useState } from "react";
import { useAuth } from "./AuthContext";
import type { Load } from "./useCoreGet";

export interface Poll<T> {
  result: Load<T>;
  /** True while the last refresh failed; `result` keeps the last good data. */
  failing: boolean;
}

/**
 * Load one core path now and again every `intervalMs`. A failed refresh keeps the data on screen
 * and sets `failing`, so a brief network gap does not blank a live dashboard.
 */
export function useCorePoll<T>(path: string | null, intervalMs: number): Poll<T> {
  const { get } = useAuth();
  const [poll, setPoll] = useState<Poll<T>>({ result: { state: "loading" }, failing: false });
  useEffect(() => {
    if (path === null) return;
    let live = true;
    let busy = false;
    setPoll({ result: { state: "loading" }, failing: false });
    const refresh = () => {
      if (busy) return;
      busy = true;
      get<T>(path)
        .then((data) => live && setPoll({ result: { state: "ready", data }, failing: false }))
        .catch((error: { status?: number }) => {
          if (!live) return;
          setPoll((previous) =>
            previous.result.state === "ready"
              ? { ...previous, failing: true }
              : { result: { state: "error", status: error.status }, failing: false },
          );
        })
        .finally(() => {
          busy = false;
        });
    };
    refresh();
    const timer = window.setInterval(refresh, intervalMs);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [get, path, intervalMs]);
  return poll;
}
