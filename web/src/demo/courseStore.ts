import { useSyncExternalStore } from "react";
import { COURSE, type CourseModule, type Lesson } from "./data/course";

/*
 * Course content with versions. Learners see only the published version of each lesson;
 * an instructor edits a draft, and the draft reaches learners only when approved.
 * Every change lands in the history with who, when, and a comment.
 * Proposed: core /v1/content replaces this; until then it lives in localStorage.
 */

export interface StoredLesson {
  id: string;
  published: Lesson | null;
  draft: Lesson | null;
  version: number;
}

export interface StoredModule {
  n: number;
  code: string;
  title: string;
  lessons: StoredLesson[];
}

export type ChangeAction = "Izveidota" | "Labota" | "Apstiprināta un publicēta" | "Melnraksts atmests";

export interface Change {
  id: string;
  date: string; // YYYY-MM-DD
  actor: string;
  lessonId: string;
  action: ChangeAction;
  version: number;
  comment: string;
  summary: string[];
}

export interface Content {
  modules: StoredModule[];
  history: Change[];
}

export const INSTRUCTOR_ID = "I-07";
const KEY = "zs.demo.content.v1";
const today = () => new Date().toISOString().slice(0, 10);
const daysAgo = (n: number) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;

function seed(): Content {
  const modules: StoredModule[] = COURSE.map((m) => ({
    n: m.n,
    code: m.code,
    title: m.title,
    lessons: m.lessons.map((l) => ({ id: l.id, published: clone(l), draft: null, version: 1 })),
  }));
  const history: Change[] = COURSE.flatMap((m, i) =>
    m.lessons.map((l) => ({
      id: `h-${l.id}`,
      date: daysAgo(30 - i),
      actor: INSTRUCTOR_ID,
      lessonId: l.id,
      action: "Apstiprināta un publicēta" as const,
      version: 1,
      comment: "Pirmā versija pēc LV TCCC 2026 slaidiem.",
      summary: [],
    })),
  );
  // One pending draft, so the approval flow is visible from the start.
  const l63 = modules[2].lessons[2];
  const draft = clone(l63.published!);
  draft.qs.push({
    id: "6.3-d1",
    sec: 1,
    q: "Cik ilgi tur spiedienu uz satamponētu brūci kakla zonā?",
    o: ["Vismaz 3 minūtes", "10 sekundes", "Tikai līdz pārsēja uzlikšanai"],
    a: 0,
  });
  l63.draft = draft;
  history.unshift({
    id: "h-6.3-d1",
    date: daysAgo(1),
    actor: INSTRUCTOR_ID,
    lessonId: "6.3",
    action: "Labota",
    version: 1,
    comment: "Pievienots jautājums par kakla zonu (6. modulis, 33. slaids).",
    summary: ["+1 jautājums"],
  });
  return { modules, history };
}

function load(): Content {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw) as Content;
  } catch {
    // Storage blocked or corrupt: start from the seed.
  }
  return seed();
}

let state = load();
const listeners = new Set<() => void>();

function save(next: Content) {
  state = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    // The demo still works for this page view.
  }
  listeners.forEach((l) => l());
}

export function useContent(): Content {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

/* ---------- what learners see ---------- */

const publishedCache = new WeakMap<Content, CourseModule[]>();

/** The course as learners see it: published versions only. */
export function getCourse(c: Content = state): CourseModule[] {
  let course = publishedCache.get(c);
  if (!course) {
    course = c.modules.map((m) => ({ n: m.n, code: m.code, title: m.title, lessons: m.lessons.flatMap((l) => (l.published ? [l.published] : [])) }));
    publishedCache.set(c, course);
  }
  return course;
}

export function getLessons(c: Content = state) {
  return getCourse(c).flatMap((m) => m.lessons.map((l) => ({ ...l, module: m })));
}

export function findLesson(id: string, c: Content = state) {
  return getLessons(c).find((l) => l.id === id);
}

/** Subscribes a learner screen to content changes and returns the published course. */
export function useCourse() {
  const c = useContent();
  return { course: getCourse(c), lessons: getLessons(c), lessonById: (id: string) => findLesson(id, c) };
}

/* ---------- instructor actions ---------- */

function summarize(before: Lesson | null, after: Lesson): string[] {
  if (!before) return ["Jauna nodarbība"];
  const out: string[] = [];
  if (before.title !== after.title) out.push(`Nosaukums: «${before.title}» → «${after.title}»`);
  if (before.key !== after.key) out.push("Galvenā doma mainīta");
  const ds = after.secs.length - before.secs.length;
  if (ds) out.push(`${ds > 0 ? "+" : ""}${ds} sadaļa(s)`);
  else if (JSON.stringify(before.secs) !== JSON.stringify(after.secs)) out.push("Sadaļu teksts labots");
  const dq = after.qs.length - before.qs.length;
  if (dq) out.push(`${dq > 0 ? "+" : ""}${dq} jautājums(-i)`);
  else if (JSON.stringify(before.qs) !== JSON.stringify(after.qs)) out.push("Jautājumi laboti");
  return out.length ? out : ["Bez satura izmaiņām"];
}

function withLesson(id: string, fn: (l: StoredLesson) => void): Content {
  const next = clone(state);
  for (const m of next.modules) for (const l of m.lessons) if (l.id === id) fn(l);
  return next;
}

function log(next: Content, lessonId: string, action: ChangeAction, version: number, comment: string, summary: string[]) {
  next.history.unshift({ id: `h-${Date.now()}`, date: today(), actor: INSTRUCTOR_ID, lessonId, action, version, comment, summary });
}

export function saveDraft(id: string, lesson: Lesson, comment: string): void {
  let base: Lesson | null = null;
  let version = 0;
  const next = withLesson(id, (l) => {
    base = l.draft ?? l.published;
    version = l.version;
    l.draft = clone(lesson);
  });
  log(next, id, "Labota", version, comment, summarize(base, lesson));
  save(next);
}

export function approve(id: string, comment: string): void {
  let version = 0;
  let summary: string[] = [];
  const next = withLesson(id, (l) => {
    if (!l.draft) return;
    summary = summarize(l.published, l.draft);
    l.published = l.draft;
    l.draft = null;
    l.version += 1;
    version = l.version;
  });
  log(next, id, "Apstiprināta un publicēta", version, comment, summary);
  save(next);
}

export function discard(id: string): void {
  let version = 0;
  const next = withLesson(id, (l) => {
    l.draft = null;
    version = l.version;
  });
  log(next, id, "Melnraksts atmests", version, "", []);
  save(next);
}

export function addLesson(moduleN: number): string {
  const next = clone(state);
  const m = next.modules.find((x) => x.n === moduleN)!;
  const id = `${moduleN}.${m.lessons.length + 1}`;
  m.lessons.push({
    id,
    published: null,
    version: 0,
    draft: { id, title: "Jauna nodarbība", min: 5, key: "", secs: [{ h: "Sadaļa", slide: "", p: "" }], qs: [] },
  });
  log(next, id, "Izveidota", 0, "", ["Jauna nodarbība"]);
  save(next);
  return id;
}

export function resetContent(): void {
  save(seed());
}
