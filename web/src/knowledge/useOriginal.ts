import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";

export type OriginalState =
  | { state: "idle" }
  | { state: "loading" }
  | { state: "ready"; url: string }
  | { state: "error" };

/**
 * Fetch the stored original with the bearer token and hand back an object URL, because an
 * <iframe> or a link cannot send an Authorization header. The URL is revoked when the version
 * changes or the page closes. Pass null to skip.
 */
export function useOriginal(versionId: string | null): OriginalState {
  const { knowledgeBlob } = useAuth();
  const [result, setResult] = useState<OriginalState>({ state: "idle" });
  useEffect(() => {
    if (versionId === null) return;
    let live = true;
    let url: string | null = null;
    setResult({ state: "loading" });
    knowledgeBlob(`/v1/versions/${versionId}/original`)
      .then((blob) => {
        url = URL.createObjectURL(blob);
        if (live) setResult({ state: "ready", url });
        else URL.revokeObjectURL(url);
      })
      .catch(() => live && setResult({ state: "error" }));
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [knowledgeBlob, versionId]);
  return result;
}
