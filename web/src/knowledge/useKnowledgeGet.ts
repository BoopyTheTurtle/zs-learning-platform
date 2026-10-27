import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import type { Load } from "../auth/useCoreGet";

/**
 * Load one knowledge path with the caller's token. Pass null to skip. `reload` fetches again
 * and keeps the current data on screen until the new data arrives.
 */
export function useKnowledgeGet<T>(path: string | null): Load<T> & { reload: () => void } {
  const { knowledge } = useAuth();
  const [result, setResult] = useState<Load<T>>({ state: "loading" });
  const [tick, setTick] = useState(0);
  const loadedPath = useRef<string | null>(null);
  useEffect(() => {
    if (path === null) return;
    let live = true;
    if (loadedPath.current !== path) setResult({ state: "loading" });
    knowledge<T>(path)
      .then((data) => {
        if (!live) return;
        loadedPath.current = path;
        setResult({ state: "ready", data });
      })
      .catch((error: { status?: number }) => live && setResult({ state: "error", status: error.status }));
    return () => {
      live = false;
    };
  }, [knowledge, path, tick]);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { ...result, reload };
}
