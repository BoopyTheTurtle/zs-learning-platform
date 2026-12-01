/**
 * Sample module tests for the core mock (see core.ts): `GET /v1/modules/{id}/test`, and the
 * attempt, read, and submit operations of contracts/core.openapi.yaml. core.ts calls `testRoute`
 * for those paths and shares `bestScore` with its progress answers, so a passed test shows on the
 * course page. Every question cites a page of its module's sample document.
 *
 * The questions are invented samples about ordinary duty matters, not course content, and carry no
 * medical content. Module 1 has five choice questions (get four right to complete it). Module 2
 * ends with a free-text question, which waits for evaluation (grading is a later ticket). State
 * lives in memory: a reload forgets attempts.
 *
 * The course also has a final test (`FINAL_TEST_ID`): two choice questions drawn from each module,
 * pass mark 80, two attempts. It follows core's rules: 409 `modules_incomplete` until every module
 * is complete, 409 `attempts_exhausted` after the second attempt.
 */
type Lang = "lv" | "en";
type Text = Record<Lang, string>;

const PASS_MARK = 80;

interface Sample {
  id: string;
  type: "single" | "multi" | "free_text";
  text: Text;
  options: { id: string; text: Text; correct: boolean }[];
  explanation: Text;
  page: number;
}

const opt = (id: string, lv: string, en: string, correct = false) => ({ id, text: { lv, en }, correct });
const qid = (n: number) => `b1000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

const CHOICE: Sample[] = [
  {
    id: qid(1),
    type: "single",
    text: { lv: "Kad dežūrants reģistrē ziņojumu žurnālā?", en: "When does the duty officer enter a report in the log?" },
    options: [
      opt("a", "Tajā pašā minūtē", "In the same minute", true),
      opt("b", "Maiņas beigās", "At the end of the shift"),
      opt("c", "Nākamajā dienā", "The next day"),
    ],
    explanation: {
      lv: "Katru ziņojumu reģistrē dežūrdaļas žurnālā tajā pašā minūtē, kad to pieņem.",
      en: "Every report goes into the duty log in the same minute it is received.",
    },
    page: 3,
  },
  {
    id: qid(2),
    type: "multi",
    text: { lv: "Ko dežūrants pieraksta, pieņemot ziņojumu?", en: "What does the duty officer write down when taking a report?" },
    options: [
      opt("a", "Laiku", "The time", true),
      opt("b", "Ziņotāja vārdu", "The reporter's name", true),
      opt("c", "Īsu situācijas aprakstu", "A short description of the situation", true),
      opt("d", "Ziņotāja ģimenes stāvokli", "The reporter's marital status"),
    ],
    explanation: {
      lv: "Dežūrants pieraksta laiku, ziņotāja vārdu un īsu situācijas aprakstu, un atkārto ziņojumu ziņotājam.",
      en: "The duty officer notes the time, the reporter's name, and a short description, and repeats the report back.",
    },
    page: 2,
  },
  {
    id: qid(3),
    type: "single",
    text: { lv: "Kā izlabo kļūdu žurnāla ierakstā?", en: "How is a mistake in a log entry corrected?" },
    options: [
      opt("a", "Izdzēš ierakstu", "The entry is deleted"),
      opt("b", "Ar jaunu ierakstu un norādi uz iepriekšējo", "With a new entry that points to the earlier one", true),
      opt("c", "Pārraksta ierakstu", "The entry is overwritten"),
    ],
    explanation: {
      lv: "Ieraksts nav labojams. Kļūdu izlabo ar jaunu ierakstu un norādi uz iepriekšējo.",
      en: "An entry cannot be edited. A mistake is corrected with a new entry that points to the earlier one.",
    },
    page: 3,
  },
  {
    id: qid(4),
    type: "multi",
    text: { lv: "Kad pārbauda sakarus ar apakšvienībām?", en: "When are communications with sub-units checked?" },
    options: [
      opt("a", "Katras maiņas sākumā", "At the start of every shift", true),
      opt("b", "Katras maiņas beigās", "At the end of every shift", true),
      opt("c", "Reizi nedēļā", "Once a week"),
      opt("d", "Tikai pēc traucējumiem", "Only after a disruption"),
    ],
    explanation: {
      lv: "Sakarus pārbauda katras maiņas sākumā un beigās. Neizdevušos pārbaudi atkārto un reģistrē žurnālā.",
      en: "Communications are checked at the start and end of every shift. A failed check is repeated and logged.",
    },
    page: 6,
  },
  {
    id: qid(5),
    type: "single",
    text: { lv: "Kā nodod maiņu?", en: "How is a shift handed over?" },
    options: [
      opt("a", "Pa radio", "By radio"),
      opt("b", "Ar īsziņu", "By text message"),
      opt("c", "Klātienē, kopā pārskatot žurnālu", "In person, reviewing the log together", true),
    ],
    explanation: {
      lv: "Maiņu nodod klātienē. Iepriekšējais dežūrants pārskata žurnālu kopā ar nākamo un parakstās par nodošanu.",
      en: "A shift is handed over in person. The outgoing officer reviews the log with the next one and signs.",
    },
    page: 5,
  },
];

const GUARD: Sample[] = [
  {
    id: qid(11),
    type: "single",
    text: { lv: "Kā pieņem posteni?", en: "How is a post taken over?" },
    options: [
      opt("a", "Pa tālruni", "By telephone"),
      opt("b", "Klātienē", "In person", true),
      opt("c", "Ar īsziņu", "By text message"),
    ],
    explanation: { lv: "Posteni pieņem klātienē.", en: "A post is taken over in person." },
    page: 2,
  },
  {
    id: qid(12),
    type: "multi",
    text: { lv: "Ko sargs pārbauda, pieņemot posteni?", en: "What does the guard check when taking over a post?" },
    options: [
      opt("a", "Inventāru", "The inventory", true),
      opt("b", "Sakarus", "The communications", true),
      opt("c", "Žurnālu", "The log", true),
      opt("d", "Ēdienkarti", "The menu"),
    ],
    explanation: {
      lv: "Sargs pārbauda inventāru, sakarus un žurnālu, un ar parakstu apliecina pieņemšanu.",
      en: "The guard checks the inventory, communications, and log, and signs to confirm the handover.",
    },
    page: 2,
  },
  {
    id: qid(13),
    type: "single",
    text: { lv: "Kam sargs ziņo trauksmes gadījumā?", en: "Whom does the guard report to in an alarm?" },
    options: [
      opt("a", "Kaimiņu postenim", "The neighboring post"),
      opt("b", "Dežūrdaļai", "The duty desk", true),
      opt("c", "Nevienam", "Nobody"),
    ],
    explanation: { lv: "Trauksmes gadījumā sargs ziņo dežūrdaļai.", en: "In an alarm the guard reports to the duty desk." },
    page: 3,
  },
  {
    id: qid(14),
    type: "free_text",
    text: { lv: "Ko sargs paziņo, ziņojot par trauksmi?", en: "What does the guard say when reporting an alarm?" },
    options: [],
    explanation: {
      lv: "Sargs nosauc vietu un notikuma raksturu un gaida tālākos norādījumus.",
      en: "The guard names the place and the nature of the event and waits for further instructions.",
    },
    page: 3,
  },
];

const GROUND: Sample[] = [
  {
    id: qid(21),
    type: "single",
    text: { lv: "Kā pagriež karti?", en: "How is a map turned?" },
    options: [
      opt("a", "Lai ziemeļi sakristu ar kompasa bultiņu", "So north matches the compass needle", true),
      opt("b", "Lai mērķis būtu augšā", "So the target is at the top"),
      opt("c", "Pēc saules", "By the sun"),
    ],
    explanation: {
      lv: "Karti pagriež tā, lai ziemeļu virziens sakristu ar kompasa bultiņu.",
      en: "The map is turned so that north matches the compass needle.",
    },
    page: 1,
  },
  {
    id: qid(22),
    type: "single",
    text: { lv: "Kā mēra azimutu?", en: "How is an azimuth measured?" },
    options: [
      opt("a", "No austrumiem", "From east"),
      opt("b", "Pretēji pulksteņrādītāja virzienam", "Counterclockwise"),
      opt("c", "No ziemeļiem pulksteņrādītāja virzienā, grādos", "Clockwise from north, in degrees", true),
    ],
    explanation: {
      lv: "Azimuts ir leņķis no ziemeļiem līdz virzienam uz mērķi, mērīts pulksteņrādītāja virzienā grādos.",
      en: "An azimuth is the angle from north to the direction of the target, measured clockwise in degrees.",
    },
    page: 2,
  },
  {
    id: qid(23),
    type: "multi",
    text: { lv: "Kā mēra attālumu?", en: "How is distance measured?" },
    options: [
      opt("a", "Pēc kartes mēroga", "By the map scale", true),
      opt("b", "Pēc soļiem", "By paces", true),
      opt("c", "Pēc acumēra, nekad nepārbaudot", "By eye, never checking"),
    ],
    explanation: {
      lv: "Attālumu mēra pēc kartes mēroga vai pēc soļiem, pārrēķinot tos metros.",
      en: "Distance is measured by the map scale or by paces, converted to meters.",
    },
    page: 3,
  },
];

/** The sample questions by module position. A position without a bank has no test. */
const BANKS: Record<number, Sample[]> = { 1: CHOICE, 2: GUARD, 4: GROUND };

export interface TestModule {
  id: string;
  course_id: string;
  position: number;
  document_id: string;
  version_id: string;
  test_id: string;
}

interface Attempt {
  id: string;
  /** The module of a module test; for the final test, the first module (each question names its own). */
  module: TestModule;
  /** Set on an attempt at the final test: the module each question came from, and who takes it. */
  final?: { sources: Map<string, TestModule>; learner: string; passed: boolean | null; score: number | null };
  questions: Sample[];
  number: number;
  submitted: boolean;
  answers: { question_id: string; option_ids?: string[]; text?: string }[];
}

export const FINAL_TEST_ID = "f1000000-0000-4000-8000-000000000001";
const FINAL_MAX_ATTEMPTS = 2;
const FINAL_PER_MODULE = 2;

function finalAttemptsOf(learner: string): Attempt[] {
  return [...attempts.values()].filter((a) => a.final?.learner === learner);
}

/** The learner's state at the final test, as `FinalTestProgress` of the contract. */
export function finalProgress(learner: string, unlocked: boolean) {
  const mine = finalAttemptsOf(learner);
  const open = mine.some((a) => !a.submitted);
  const scores = mine.map((a) => a.final!.score).filter((s): s is number => s !== null);
  const state = mine.some((a) => a.final!.passed)
    ? "passed"
    : !unlocked && !open
      ? "locked"
      : !open && mine.length >= FINAL_MAX_ATTEMPTS
        ? "exhausted"
        : "open";
  return {
    test_id: FINAL_TEST_ID,
    state,
    attempts_used: mine.length,
    max_attempts: FINAL_MAX_ATTEMPTS,
    best_score_percent: scores.length ? Math.max(...scores) : null,
  };
}

const attempts = new Map<string, Attempt>();
const counts = new Map<string, number>();

/** Best final score by module id, for the progress answers in core.ts. */
export const bestScore = new Map<string, number>();

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const notFound = () => json({ detail: "not found" }, 404);

function view(attempt: Attempt, lang: Lang) {
  return {
    id: attempt.id,
    test_id: attempt.final ? FINAL_TEST_ID : attempt.module.test_id,
    kind: attempt.final ? "final" : "module",
    module_id: attempt.final ? null : attempt.module.id,
    number: attempt.number,
    state: attempt.submitted ? "submitted" : "open",
    started_at: "2026-10-30T09:00:00Z",
    submitted_at: attempt.submitted ? "2026-10-30T09:05:00Z" : null,
    attempts_left: attempt.final ? Math.max(0, FINAL_MAX_ATTEMPTS - finalAttemptsOf(attempt.final.learner).length) : null,
    // The learner sees no correct answer and no explanation before submitting.
    questions: attempt.questions.map((q) => ({
      id: q.id,
      version: 1,
      type: q.type,
      text: q.text[lang],
      options: q.options.map((o) => ({ id: o.id, text: o.text[lang] })),
      answer_max_chars: q.type === "free_text" ? 6000 : null,
    })),
    ...(attempt.submitted ? { result: result(attempt, lang) } : {}),
  };
}

/** Choice questions score by rule; multi-select is all or nothing. Free text waits for a human. */
function result(attempt: Attempt, lang: Lang) {
  const answers = attempt.questions.map((q) => {
    const given = attempt.answers.find((a) => a.question_id === q.id);
    const chosen = given?.option_ids ?? [];
    const right = q.options.filter((o) => o.correct).map((o) => o.id);
    const free = q.type === "free_text";
    const correct = free ? null : chosen.length === right.length && right.every((id) => chosen.includes(id));
    return {
      answer_id: `${attempt.id}:${q.id}`,
      question_id: q.id,
      question_version: 1,
      type: q.type,
      answer: free ? { text: given?.text ?? "" } : { option_ids: chosen },
      correct,
      ...(free ? {} : { correct_option_ids: right }),
      explanation: q.explanation[lang],
      source: {
        document_id: (attempt.final?.sources.get(q.id) ?? attempt.module).document_id,
        version_id: (attempt.final?.sources.get(q.id) ?? attempt.module).version_id,
        page: q.page,
      },
      grade: correct === null ? null : { evaluated_by: "rule" },
      grade_history: [],
      review: { state: free ? "awaiting_human" : "none", reason: free ? "ai_off" : null },
    };
  });
  const pending = answers.filter((a) => a.correct === null).length;
  const correct = answers.filter((a) => a.correct).length;
  const total = answers.length;
  const waiting = pending > 0;
  const score = waiting ? null : Math.floor((correct * 100) / total + 0.5);
  const passed = waiting ? null : score! >= PASS_MARK;
  if (attempt.final) {
    Object.assign(attempt.final, { passed, score });
    return {
      attempt_id: attempt.id,
      test_id: FINAL_TEST_ID,
      kind: "final",
      number: attempt.number,
      status: waiting ? "awaiting_review" : "final",
      total,
      correct,
      score_percent: score,
      pass_mark_percent: PASS_MARK,
      passed,
      pending_answers: pending,
      critical_missed: 0,
      answers,
    };
  }
  if (score !== null) bestScore.set(attempt.module.id, Math.max(score, bestScore.get(attempt.module.id) ?? 0));
  // Module 1 starts passed in core.ts, so it stays complete after a poor attempt.
  const done = (bestScore.get(attempt.module.id) ?? (attempt.module.position === 1 ? 90 : 0)) >= PASS_MARK;
  return {
    attempt_id: attempt.id,
    test_id: attempt.module.test_id,
    kind: "module",
    number: attempt.number,
    status: waiting ? "awaiting_review" : "final",
    total,
    correct,
    score_percent: score,
    pass_mark_percent: PASS_MARK,
    passed,
    pending_answers: pending,
    critical_missed: 0,
    answers,
    module_progress: { module_id: attempt.module.id, status: done ? "completed" : "in_progress" },
  };
}

/** Answers the module test operations, or null for a path that is not one of them. */
export function testRoute(
  rest: string,
  method: string,
  lang: Lang,
  init: RequestInit | undefined,
  modules: TestModule[],
  /** The caller, and whether every module is complete for them (the final test's lock). */
  caller: { learner: string; unlocked: boolean } = { learner: "learner1", unlocked: false },
): Response | null {
  if (rest === `/v1/tests/${FINAL_TEST_ID}` && method === "GET") {
    const drawable = modules.flatMap((m) => (BANKS[m.position] ?? []).filter((q) => q.type !== "free_text"));
    return json({
      id: FINAL_TEST_ID,
      course_id: modules[0]?.course_id,
      kind: "final",
      module_id: null,
      pass_mark_percent: PASS_MARK,
      max_attempts: FINAL_MAX_ATTEMPTS,
      composition: { mode: "random_per_module", per_module: modules.map((m) => ({ module_id: m.id, count: FINAL_PER_MODULE })) },
      question_count: drawable.length,
    });
  }
  if (rest === `/v1/tests/${FINAL_TEST_ID}/attempts` && method === "POST") {
    const mine = finalAttemptsOf(caller.learner);
    const open = mine.find((a) => !a.submitted);
    if (open) return json(view(open, lang));
    if (!caller.unlocked) return json({ detail: "the final test opens when every module is complete", code: "modules_incomplete" }, 409);
    if (mine.length >= FINAL_MAX_ATTEMPTS) return json({ detail: "no attempt is left at this test", code: "attempts_exhausted" }, 409);
    const sources = new Map<string, TestModule>();
    const drawn: Sample[] = [];
    for (const module of modules) {
      // A second attempt draws from the other end of the bank, as a random draw would differ.
      const bank = (BANKS[module.position] ?? []).filter((q) => q.type !== "free_text");
      for (const q of (mine.length % 2 === 0 ? bank : [...bank].reverse()).slice(0, FINAL_PER_MODULE)) {
        drawn.push(q);
        sources.set(q.id, module);
      }
    }
    const number = mine.length + 1;
    const id = `b3000000-0000-4000-8000-${String(attempts.size + 1).padStart(12, "0")}`;
    const attempt: Attempt = {
      id,
      module: modules[0],
      final: { sources, learner: caller.learner, passed: null, score: null },
      questions: drawn,
      number,
      submitted: false,
      answers: [],
    };
    attempts.set(id, attempt);
    return json(view(attempt, lang), 201);
  }
  const test = rest.match(/^\/v1\/modules\/([^/]+)\/test$/);
  if (test && method === "GET") {
    const module = modules.find((m) => m.id === test[1]);
    const bank = module && BANKS[module.position];
    if (!module || !bank) return notFound();
    return json({
      id: module.test_id,
      course_id: module.course_id,
      kind: "module",
      module_id: module.id,
      pass_mark_percent: PASS_MARK,
      max_attempts: null,
      question_count: bank.length,
    });
  }
  const start = rest.match(/^\/v1\/tests\/([^/]+)\/attempts$/);
  if (start && method === "POST") {
    const module = modules.find((m) => m.test_id === start[1]);
    const bank = module && BANKS[module.position];
    if (!module || !bank) return notFound();
    const open = [...attempts.values()].find((a) => a.module === module && !a.submitted);
    if (open) return json(view(open, lang));
    const number = (counts.get(module.id) ?? 0) + 1;
    counts.set(module.id, number);
    const id = `b2000000-0000-4000-8000-${module.position}${String(number).padStart(11, "0")}`;
    const attempt: Attempt = { id, module, questions: bank, number, submitted: false, answers: [] };
    attempts.set(id, attempt);
    return json(view(attempt, lang), 201);
  }
  const one = rest.match(/^\/v1\/test-attempts\/([^/]+)(\/submit)?$/);
  if (one) {
    const attempt = attempts.get(one[1]);
    if (!attempt) return notFound();
    if (!one[2] && method === "GET") return json(view(attempt, lang));
    if (one[2] && method === "POST") {
      if (attempt.submitted) return json({ detail: "Already submitted", code: "already_submitted" }, 409);
      attempt.answers = (JSON.parse(String(init?.body ?? "{}")) as { answers: Attempt["answers"] }).answers;
      attempt.submitted = true;
      return json(result(attempt, lang));
    }
  }
  return null;
}
