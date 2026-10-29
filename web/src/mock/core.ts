/**
 * Sample data for the module test, answered inside the browser (`npm run dev:mock`, or
 * VITE_MOCK_CORE=1). It stands in for `GET /v1/modules/{id}`, `GET /v1/modules/{id}/test`, and the
 * attempt, read, and submit operations of contracts/core.openapi.yaml until the backend has them.
 * Everything else goes to the real services. Off by default and never part of a normal build.
 *
 * Sign-in and the source pages come from the knowledge mock, which the switch turns on with it:
 * every question cites a page of its sample document "Dežūrdaļas darba kārtība". The questions are
 * invented samples about ordinary duty matters, not course content, and carry no medical content.
 *
 * Module ...0001 has five choice questions (get four right to complete). Module ...0002 adds a
 * free-text question, which waits for evaluation (grading is a later ticket). Any other module id
 * gets module ...0001, so a course page built on its own mock can link here; "none" is a 404.
 * State lives in memory: a reload forgets attempts and completion.
 */
type Lang = "lv" | "en";
type Text = Record<Lang, string>;

const VERSION = "a1000000-0000-4000-8000-000000000001";
const DOCUMENT = "d1000000-0000-4000-8000-000000000001";
const COURSE = "b5000000-0000-4000-8000-000000000001";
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

const CHOICE: Sample[] = [
  {
    id: "b1000000-0000-4000-8000-000000000001",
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
    id: "b1000000-0000-4000-8000-000000000002",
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
    id: "b1000000-0000-4000-8000-000000000003",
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
    id: "b1000000-0000-4000-8000-000000000004",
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
    id: "b1000000-0000-4000-8000-000000000005",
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

const FREE: Sample = {
  id: "b1000000-0000-4000-8000-000000000006",
  type: "free_text",
  text: { lv: "Paskaidrojiet ar saviem vārdiem, kā rīkojas ar steidzamu ziņojumu.", en: "Explain in your own words what to do with an urgent report." },
  options: [],
  explanation: {
    lv: "Steidzamus ziņojumus nodod atbildīgajai amatpersonai nekavējoties.",
    en: "Urgent reports go to the responsible officer immediately.",
  },
  page: 4,
};

const MODULES = [
  { id: "b2000000-0000-4000-8000-000000000001", test: "b3000000-0000-4000-8000-000000000001", title: { lv: "Dežūrdaļas darbs: žurnāls un maiņa", en: "Duty room work: the log and the shift" }, questions: CHOICE },
  { id: "b2000000-0000-4000-8000-000000000002", test: "b3000000-0000-4000-8000-000000000002", title: { lv: "Dežūrdaļas darbs: ziņojumi (ar brīvo tekstu)", en: "Duty room work: reports (with free text)" }, questions: [...CHOICE.slice(0, 4), FREE] },
];

interface Attempt {
  id: string;
  test: (typeof MODULES)[number];
  number: number;
  submitted: boolean;
  answers: { question_id: string; option_ids?: string[]; text?: string }[];
}

const attempts = new Map<string, Attempt>();
const counts = new Map<string, number>();
const completed = new Set<string>();

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const notFound = () => json({ detail: "Not found" }, 404);

const moduleOf = (id: string) => (id === "none" ? undefined : (MODULES.find((m) => m.id === id) ?? MODULES[0]));

function view(attempt: Attempt, lang: Lang) {
  return {
    id: attempt.id,
    test_id: attempt.test.test,
    kind: "module",
    module_id: attempt.test.id,
    number: attempt.number,
    state: attempt.submitted ? "submitted" : "open",
    started_at: "2026-10-30T09:00:00Z",
    submitted_at: attempt.submitted ? "2026-10-30T09:05:00Z" : null,
    attempts_left: null,
    // The learner sees no correct answer and no explanation before submitting.
    questions: attempt.test.questions.map((q) => ({
      id: q.id,
      version: 1,
      type: q.type,
      text: q.text[lang],
      options: q.options.map((o) => ({ id: o.id, text: o.text[lang] })),
    })),
    ...(attempt.submitted ? { result: result(attempt, lang) } : {}),
  };
}

/** Choice questions score by rule; multi-select is all or nothing. Free text waits for a human. */
function result(attempt: Attempt, lang: Lang) {
  const answers = attempt.test.questions.map((q) => {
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
      source: { document_id: DOCUMENT, version_id: VERSION, page: q.page },
      grade: null as null | { evaluated_by: "rule" },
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
  if (passed) completed.add(attempt.test.id);
  return {
    attempt_id: attempt.id,
    test_id: attempt.test.test,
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
    answers: answers.map((a) => ({ ...a, grade: a.correct === null ? null : { evaluated_by: "rule" } })),
    module_progress: {
      module_id: attempt.test.id,
      status: completed.has(attempt.test.id) ? "completed" : "in_progress",
    },
  };
}

function route(path: string, query: URLSearchParams, init: RequestInit | undefined): Response | null {
  const lang: Lang = query.get("lang") === "en" ? "en" : "lv";
  const method = (init?.method ?? "GET").toUpperCase();
  const moduleMatch = path.match(/^\/api\/core\/v1\/modules\/([^/]+)(\/test)?$/);
  if (moduleMatch && method === "GET") {
    const mod = moduleOf(decodeURIComponent(moduleMatch[1]));
    if (!mod) return notFound();
    if (moduleMatch[2]) {
      return json({ id: mod.test, course_id: COURSE, kind: "module", module_id: mod.id, pass_mark_percent: PASS_MARK, max_attempts: null, question_count: mod.questions.length });
    }
    return json({ id: mod.id, course_id: COURSE, position: 1, title: mod.title, document_id: DOCUMENT, version_id: VERSION, page_count: 6, test_id: mod.test });
  }
  const start = path.match(/^\/api\/core\/v1\/tests\/([^/]+)\/attempts$/);
  if (start && method === "POST") {
    const test = MODULES.find((m) => m.test === start[1]);
    if (!test) return notFound();
    const open = [...attempts.values()].find((a) => a.test === test && !a.submitted);
    if (open) return json(view(open, lang));
    const number = (counts.get(test.id) ?? 0) + 1;
    counts.set(test.id, number);
    const attempt: Attempt = { id: `b4000000-0000-4000-8000-${test.id.slice(-1)}${String(number).padStart(11, "0")}`, test, number, submitted: false, answers: [] };
    attempts.set(attempt.id, attempt);
    return json(view(attempt, lang), 201);
  }
  const one = path.match(/^\/api\/core\/v1\/test-attempts\/([^/]+)(\/submit)?$/);
  if (one) {
    const attempt = attempts.get(decodeURIComponent(one[1]));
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

export function installCoreMock(): void {
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const parsed = new URL(url, window.location.origin);
    const response = route(parsed.pathname, parsed.searchParams, init);
    if (!response) return real(input, init);
    await new Promise((resolve) => setTimeout(resolve, 200));
    return response;
  };
  console.info("[mock] sample module tests are on: modules, tests, attempts, and feedback are answered in the browser");
}
