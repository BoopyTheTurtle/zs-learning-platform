import { useEffect, useState } from "react";
import { useAuth } from "./AuthContext";

export type Load<T> = { state: "loading" } | { state: "error"; status?: number } | { state: "ready"; data: T };

/** Load one core path with the caller's token. Pass null to skip. */
export function useCoreGet<T>(path: string | null): Load<T> {
  const { get } = useAuth();
  const [result, setResult] = useState<Load<T>>({ state: "loading" });
  useEffect(() => {
    if (path === null) return;
    let live = true;
    setResult({ state: "loading" });
    get<T>(path)
      .then((data) => live && setResult({ state: "ready", data }))
      .catch((error: { status?: number }) => live && setResult({ state: "error", status: error.status }));
    return () => {
      live = false;
    };
  }, [get, path]);
  return result;
}
