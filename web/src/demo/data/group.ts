import type { CourseModule } from "./course";
import { SCENARIOS } from "./course";
import { DEMO_LEARNER_ID } from "./seed";
import type { AnswerLog, AskLog, Learn, ModuleResult, ScenarioRun } from "../learn";

/*
 * The instructor's group. One learner (ZS-4821) is live: it reads this device's progress, so what
 * you do in the phone app shows up here. The others are generated demo data, pseudonymous only.
 * Proposed: core /v1/groups/{id}/progress replaces this.
 */

export interface LearnerView {
  id: string;
  squad: string;
  live: boolean;
  lastActive: number; // days ago
  read: string[];
  tests: Record<number, ModuleResult>;
  runs: ScenarioRun[];
  asks: AskLog[];
}

// Each demo learner: lessons read (of 8) and roughly what share of test answers they get wrong.
const OTHERS: { id: string; squad: string; level: number; readN: number; err: number; lastActive: number }[] = [
  { id: "ZS-1307", squad: "2. vads", level: 0.35, readN: 3, err: 32, lastActive: 6 },
  { id: "ZS-2276", squad: "1. vads", level: 0.72, readN: 7, err: 22, lastActive: 1 },
  { id: "ZS-3048", squad: "3. vads", level: 0.55, readN: 5, err: 27, lastActive: 3 },
  { id: "ZS-0453", squad: "2. vads", level: 0.78, readN: 8, err: 24, lastActive: 2 },
  { id: "ZS-5590", squad: "2. vads", level: 0.1, readN: 1, err: 40, lastActive: 19 },
  { id: "ZS-6625", squad: "2. vads", level: 0.65, readN: 5, err: 36, lastActive: 4 },
  { id: "ZS-7719", squad: "Štāba nodaļa", level: 0.25, readN: 2, err: 35, lastActive: 11 },
  { id: "ZS-8812", squad: "3. vads", level: 0.7, readN: 7, err: 18, lastActive: 1 },
  { id: "ZS-9134", squad: "1. vads", level: 0.86, readN: 7, err: 17, lastActive: 0 },
];

/** A stable 0–99 number per learner and question, so the demo looks the same on every load. */
function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return Math.abs(h) % 100;
}

const ASKED = [
  { q: "Kur jāuzliek žņaugs?", answered: true },
  { q: "Kāda ir MARCH PAWS secība?", answered: true },
  { q: "Cik ilgi jātur spiediens uz brūci?", answered: true },
  { q: "Kas ir pārejas zona?", answered: true },
  { q: "Ko nozīmē MIST?", answered: true },
  { q: "Kāda morfija deva jādod?", answered: false },
  { q: "Vai žņaugu drīkst atlaist, lai pārbaudītu?", answered: false },
  { q: "Cik ilgi drīkst turēt žņaugu?", answered: false },
];

function rng(seed: number) {
  let x = seed;
  return () => {
    x = (x * 16807) % 2147483647;
    return x / 2147483647;
  };
}

const daysAgo = (n: number) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);

function generate(o: (typeof OTHERS)[number], k: number, course: CourseModule[]): LearnerView {
  const r = rng(1000 + k * 77);
  const lessons = course.flatMap((m) => m.lessons);
  const read = lessons.slice(0, o.readN).map((l) => l.id);
  const tests: Record<number, ModuleResult> = {};
  for (const m of course) {
    if (!m.lessons.every((l) => read.includes(l.id))) continue;
    const answers: AnswerLog[] = m.lessons.flatMap((l) =>
      l.qs.map((q) => {
        const ok = hash(o.id + q.id) >= o.err;
        const chosen = ok ? q.a : (q.a + 1) % q.o.length;
        return { q: q.q, chosen: q.o[chosen], right: q.o[q.a], ok, lesson: l.id };
      }),
    );
    const pct = Math.round((answers.filter((a) => a.ok).length / answers.length) * 100);
    tests[m.n] = { pct, date: daysAgo(o.lastActive + 2), weak: [...new Set(answers.filter((a) => !a.ok).map((a) => a.lesson))], answers };
  }
  const runs: ScenarioRun[] =
    o.level > 0.4
      ? SCENARIOS.slice(0, o.level > 0.75 ? 2 : 1).map((sc) => {
          const pct = Math.round(38 + o.level * 42 + r() * 12);
          const lessonsInScenario = [...new Set(sc.levels.flatMap((l) => l.steps.flatMap((s) => s.rubric.map((c) => c.lesson))))];
          return { scenario: sc.id, date: daysAgo(o.lastActive), pct, missed: pct < 70 ? lessonsInScenario.slice(0, 2) : [] };
        })
      : [];
  const asks: AskLog[] = ASKED.filter(() => r() < 0.35).map((a, i) => ({ ...a, date: daysAgo(o.lastActive + i) }));
  return { id: o.id, squad: o.squad, live: false, lastActive: o.lastActive, read, tests, runs, asks };
}

/** The group as the instructor sees it, newest content applied. */
export function groupLearners(course: CourseModule[], live: Learn): LearnerView[] {
  const me: LearnerView = {
    id: DEMO_LEARNER_ID,
    squad: "1. vads",
    live: true,
    lastActive: 0,
    read: Object.keys(live.read),
    tests: live.moduleTests,
    runs: live.runs,
    asks: live.asks,
  };
  return [me, ...OTHERS.map((o, k) => generate(o, k, course))];
}
