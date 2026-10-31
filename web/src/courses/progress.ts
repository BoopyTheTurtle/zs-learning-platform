import type { ModuleProgress } from "./types";

/** Positions from 1 to the last module that no module holds, for example [5] when module 5 is missing. */
export function missingPositions(modules: { position: number }[]): number[] {
  const have = new Set(modules.map((m) => m.position));
  const last = Math.max(0, ...have);
  const gaps: number[] = [];
  for (let n = 1; n <= last; n += 1) if (!have.has(n)) gaps.push(n);
  return gaps;
}

export type ModuleState = "not_started" | "in_progress" | "test_passed";

/** What the module list shows: a passed test wins; any viewed slide or attempt is progress. */
export function moduleState(progress: ModuleProgress | undefined): ModuleState {
  if (!progress) return "not_started";
  if (progress.test.passed) return "test_passed";
  return progress.slides_viewed > 0 || progress.test.attempts > 0 ? "in_progress" : "not_started";
}

/** Share of modules completed, in percent. A course without modules shows 0. */
export function courseFraction(completed: number, total: number): number {
  return total > 0 ? (completed / total) * 100 : 0;
}
