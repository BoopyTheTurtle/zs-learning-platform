import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import type { DraftingJob, QuestionDraftRequest } from "./types";

/** How long the page waits between two looks at a running job. */
export const POLL_MS = 2000;

export function isActive(job: DraftingJob | null): boolean {
  return job !== null && (job.status === "queued" || job.status === "running");
}

/**
 * The drafting job of one module (#242, AUT-02): asks for drafts, polls the job until it ends, and
 * finds the module's latest job again after a reload. `onFinished` runs once when a job this page
 * watched ends, so the page reloads the module's questions.
 */
export function useDraftingJob(moduleId: string, enabled: boolean, onFinished: () => void) {
  const { get, post } = useAuth();
  const [job, setJob] = useState<DraftingJob | null>(null);
  const [starting, setStarting] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);
  const fresh = useRef(false);
  const finished = useRef(onFinished);
  finished.current = onFinished;

  useEffect(() => {
    if (!enabled) return;
    let off = false;
    get<DraftingJob>(`/v1/modules/${moduleId}/drafting-job`)
      .then((latest) => {
        if (!off) setJob(latest);
      })
      .catch(() => undefined); // none yet (404), or not to be seen: no job to show
    return () => {
      off = true;
    };
  }, [get, moduleId, enabled]);

  useEffect(() => {
    if (!job || !isActive(job)) return;
    let off = false;
    const delay = fresh.current ? 0 : POLL_MS;
    fresh.current = false;
    const timer = setTimeout(() => {
      get<DraftingJob>(`/v1/drafting-jobs/${job.id}`)
        .then((next) => {
          if (off) return;
          setJob(next);
          if (!isActive(next)) finished.current();
        })
        .catch((error) => {
          if (!off) setFailure(error);
        });
    }, delay);
    return () => {
      off = true;
      clearTimeout(timer);
    };
  }, [get, job]);

  const start = useCallback(
    async (body?: QuestionDraftRequest) => {
      setStarting(true);
      setFailure(null);
      try {
        const path = `/v1/modules/${moduleId}/question-drafts`;
        const filed = body ? await post<DraftingJob>(path, body) : await post<DraftingJob>(path);
        fresh.current = true;
        setJob(filed);
      } catch (error) {
        setFailure(error);
      } finally {
        setStarting(false);
      }
    },
    [post, moduleId],
  );

  return { job, busy: starting || isActive(job), failure, start };
}
