import { useSyncExternalStore } from "react";
import { COURSE as SEED_COURSE, type CourseModule, type Step } from "./data/course";
import { getCourse, getLessons } from "./courseStore";

/*
 * Learning progress on this device: what was read, test results, scenario runs.
 * Proposed: core /v1/progress replaces this; until then it lives in localStorage like the rest of the demo.
 */

export interface Result {
  pct: number;
  date: string; // YYYY-MM-DD, no time of day
}

/** One answered test question, kept as text so it still reads right after the content changes. */
export interface AnswerLog {
  q: string;
  chosen: string;
  right: string;
  ok: boolean;
  lesson: string;
}

/** A module test result, with the lessons behind the wrong answers. */
export interface ModuleResult extends Result {
  weak: string[];
  answers?: AnswerLog[];
}

export interface StepLog {
  q: string;
  answer: string;
  pct: number;
  note: string;
}

export interface AskLog {
  date: string;
  q: string;
  answered: boolean;
}

export interface ScenarioRun {
  scenario: string;
  date: string;
  pct: number;
  /** Lessons behind the criteria the learner missed: they feed "Jāatkārto". */
  missed: string[];
  steps?: StepLog[];
}

export interface Learn {
  read: Record<string, string>;
  moduleTests: Record<number, ModuleResult>;
  runs: ScenarioRun[];
  asks: AskLog[];
}

const KEY = "zs.demo.learn.v4";
const today = () => new Date().toISOString().slice(0, 10);
const daysAgo = (n: number) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);

function seed(): Learn {
  return {
    read: { "3.1": daysAgo(4), "3.2": daysAgo(3), "3.3": daysAgo(2), "4.1": daysAgo(1) },
    moduleTests: { 3: seedModule3() },
    runs: [],
    asks: [
      { date: daysAgo(3), q: "Kur jāuzliek žņaugs?", answered: true },
      { date: daysAgo(2), q: "Vai žņaugu drīkst atlaist, lai pārbaudītu?", answered: false },
    ],
  };
}

/** Demo history: module 3 test with half of the lesson 3.2 questions answered wrong. */
function seedModule3(): ModuleResult {
  const m = SEED_COURSE.find((x) => x.n === 3)!;
  const answers: AnswerLog[] = m.lessons.flatMap((l) =>
    l.qs.map((q, i) => {
      const chosen = l.id === "3.2" && i % 2 === 0 ? (q.a + 1) % q.o.length : q.a;
      return { q: q.q, chosen: q.o[chosen], right: q.o[q.a], ok: chosen === q.a, lesson: l.id };
    }),
  );
  const pct = Math.round((answers.filter((a) => a.ok).length / answers.length) * 100);
  return { pct, date: daysAgo(2), weak: ["3.2"], answers };
}

function load(): Learn {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw) as Learn;
  } catch {
    // Storage blocked or corrupt: start from the seed.
  }
  return seed();
}

let state = load();
const listeners = new Set<() => void>();

function save(next: Learn) {
  state = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    // Storage blocked: progress lasts for this page view.
  }
  listeners.forEach((l) => l());
}

export function useLearn(): Learn {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

export function resetLearn(): void {
  save(seed());
}

export function markRead(lessonId: string): void {
  if (!state.read[lessonId]) save({ ...state, read: { ...state.read, [lessonId]: today() } });
}

export function saveModuleTest(n: number, pct: number, weak: string[], answers: AnswerLog[]): void {
  save({ ...state, moduleTests: { ...state.moduleTests, [n]: { pct, date: today(), weak, answers } } });
}

export function logAsk(q: string, answered: boolean): void {
  save({ ...state, asks: [...state.asks, { date: today(), q, answered }] });
}

export function saveRun(run: Omit<ScenarioRun, "date">): void {
  save({ ...state, runs: [...state.runs, { ...run, date: today() }] });
}

/* ---------- derived progress ---------- */

export const PASS = 70;

export function moduleProgress(m: CourseModule, s: Learn) {
  const read = m.lessons.filter((l) => s.read[l.id]).length;
  return { read, total: m.lessons.length, test: s.moduleTests[m.n] ?? null };
}

export function overall(s: Learn) {
  const total = getLessons().length;
  const read = getLessons().filter((l) => s.read[l.id]).length;
  const scores = getCourse().map((m) => s.moduleTests[m.n]?.pct).filter((p): p is number => p !== undefined);
  const avg = scores.length ? Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : null;
  return { read, total, pct: Math.round((read / total) * 100), avg, tested: scores.length, modules: getCourse().length, runs: s.runs.length };
}

/** The next step: the first unread lesson, or the test of a module whose lessons are all read. */
export function nextStep(s: Learn): { label: string; to: string } | null {
  for (const m of getCourse()) {
    const unread = m.lessons.find((l) => !s.read[l.id]);
    if (unread) return { label: `${unread.id} ${unread.title}`, to: `/demo/m/macibas/${unread.id}` };
    if (!s.moduleTests[m.n]) return { label: `${m.n}. moduļa tests`, to: `/demo/m/macibas/modulis/${m.n}` };
  }
  return null;
}

export interface Review {
  lessonId: string;
  why: string;
}

/** What to revise: lessons behind wrong module-test answers, then behind missed scenario criteria. */
export function toReview(s: Learn): Review[] {
  const out: Review[] = [];
  for (const m of getCourse()) {
    const t = s.moduleTests[m.n];
    for (const id of t?.weak ?? []) out.push({ lessonId: id, why: `Moduļa tests ${t!.pct}%` });
  }
  const last = s.runs[s.runs.length - 1];
  for (const id of last?.missed ?? []) {
    if (!out.some((r) => r.lessonId === id) && getLessons().some((l) => l.id === id)) out.push({ lessonId: id, why: "Scenārijā izlaists" });
  }
  return out;
}

export function moduleOfLesson(id: string) {
  return getCourse().find((m) => m.lessons.some((l) => l.id === id));
}

/* ---------- simulated AI evaluation of a free-text answer ---------- */

export interface Evaluation {
  hit: Step["rubric"];
  miss: Step["rubric"];
  pitfalls: string[];
  pct: number;
}

/**
 * Prototype stand-in for the local model: checks the answer against the course criteria
 * for this step. The real system sends the answer and the criteria to ai-gateway.
 */
export function evaluate(step: Step, text: string): Evaluation {
  const t = text.toLowerCase();
  const hit = step.rubric.filter((r) => new RegExp(r.kw, "i").test(t));
  const miss = step.rubric.filter((r) => !hit.includes(r));
  const pitfalls = step.pitfalls.filter((p) => new RegExp(p.kw, "i").test(t)).map((p) => p.explain);
  const pct = Math.max(0, Math.round((hit.length / step.rubric.length) * 100) - pitfalls.length * 25);
  return { hit, miss, pitfalls, pct };
}
