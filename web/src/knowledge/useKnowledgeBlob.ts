import { useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";

export type BlobState =
  | { state: "loading" }
  | { state: "ready"; url: string }
  | { state: "error" };

/**
 * Fetch a knowledge file (a page image) with the bearer token and hand back an object URL,
 * because an <img> cannot send an Authorization header. The URL is revoked when the path changes
 * or the component goes away. The previous image stays up until the next one arrives, so paging
 * does not flash.
 */
export function useKnowledgeBlob(path: string): BlobState {
  const { knowledgeBlob } = useAuth();
  const [result, setResult] = useState<BlobState>({ state: "loading" });
  useEffect(() => {
    let live = true;
    let url: string | null = null;
    knowledgeBlob(path)
      .then((blob) => {
        url = URL.createObjectURL(blob);
        if (live) setResult({ state: "ready", url });
        else URL.revokeObjectURL(url);
      })
      .catch(() => live && setResult({ state: "error" }));
    return () => {
      live = false;
      // Revoke after the next image has replaced this one, never while it is on screen.
      if (url) setTimeout(() => URL.revokeObjectURL(url!), 1000);
    };
  }, [knowledgeBlob, path]);
  return result;
}
