import type { Attempt, AuditEvent, Profile, Proposal } from "./types";

/*
 * Fictional demo data. Pseudonymous IDs only (ADR-0012); unit labels carry "(demo)".
 * Every number on the dashboards that comes from here is shown with a DEMO mark.
 */

const DAY = 86_400_000;
export function daysAgo(n: number, hour = 9): string {
  const d = new Date(Date.now() - n * DAY);
  d.setHours(hour, 15, 0, 0);
  return d.toISOString();
}

export const DEMO_LEARNER_ID = "ZS-4821";

export const DEMO_PROFILE: Profile = {
  nickname: "Mārtiņš",
  unit: "1. kājnieku rota (demo)",
  role: "Strēlnieks",
  lastCls: "2026-03",
  baseline: { correct: 3, total: 5 },
};

/** Earlier practice: tourniquet and evacuation papers missed twice, so R7 lists them. */
export function seedAttempts(): Attempt[] {
  const a = (decisionId: string, topic: string, correct: boolean, day: number, kind: Attempt["kind"] = "scenario"): Attempt => ({
    decisionId,
    topic,
    chosen: correct ? "key" : "other",
    correct,
    at: daysAgo(day),
    kind,
  });
  return [
    a("b1", "tfc-march", true, 26, "check"),
    a("b2", "cuf-fire", true, 26, "check"),
    a("b3", "cuf-airway", false, 26, "check"),
    a("b4", "ifak", true, 26, "check"),
    a("b5", "tacevac-docs", false, 26, "check"),
    a("d1", "cuf-fire", true, 20),
    a("d2", "cuf-tourniquet", false, 20),
    a("d3", "cuf-airway", true, 20),
    a("d1", "cuf-fire", true, 13),
    a("d2", "cuf-tourniquet", true, 13),
    a("d4", "tfc-march", false, 13),
    a("d5", "tacevac-docs", false, 9),
    a("d4", "tfc-march", true, 6),
    a("d2", "cuf-tourniquet", false, 4),
    a("d3", "cuf-airway", true, 4),
    a("d5", "tacevac-docs", true, 2),
    a("d1", "cuf-fire", true, 1),
  ];
}

/** Days with any practice in the last week, oldest first: drives the streak and weekly bars. */
export const SEED_MINUTES_BY_DAY = [0, 4, 6, 0, 5, 3, 0];

const checksOk = [
  { label: "Lēmumi un atbildes ņemti no jautājumu bankas", ok: true },
  { label: "Līmenis: CLS (nav mediķu procedūru)", ok: true },
  { label: "Nav aizliegto terminu: zāļu devas, reālas vietas, vienības", ok: true },
  { label: "Garuma ierobežojums ievērots", ok: true },
];

export function seedProposals(): Proposal[] {
  return [
    {
      id: "P-104",
      kind: "scenario_story",
      title: "Nakts patruļa: ievainojums rokā",
      topic: "cuf-tourniquet",
      createdAt: daysAgo(0, 7),
      createdBy: "AI scenāriju palīgs",
      status: "draft",
      version: 1,
      draft:
        "Nakts, neliels sals. Patruļa šķērso klajumu starp divām mežmalām. No labās puses atskan šāvieni, un biedrs, kas iet aiz tevis, saķer apakšdelmu. Caur piedurkni strauji izplūst asinis. Jūs abi esat atklātā vietā.",
      decisionIds: ["d1", "d2", "d3"],
      refs: [
        { module: 3, slide: 4 },
        { module: 3, slide: 9 },
        { module: 8, slide: 9 },
      ],
      checks: checksOk,
      history: [{ version: 1, at: daysAgo(0, 7), by: "AI scenāriju palīgs", note: "Melnraksts izveidots tēmai «Žņaugs ugunsdarbības zonā» (3 kursantiem tā ir vāja tēma)." }],
    },
    {
      id: "P-103",
      kind: "scenario_story",
      title: "Pilsētvide: šķembu ievainojums",
      topic: "hemorrhage",
      createdAt: daysAgo(1, 15),
      createdBy: "AI scenāriju palīgs",
      status: "draft",
      version: 1,
      draft:
        "Pamesta noliktava pilsētas nomalē. Pēc sprādziena biedrs sēž pie sienas, bikšu stara augšdaļa piesūcas ar asinīm. Uguns ir apspiesta, nodaļa nodrošina perimetru.",
      decisionIds: ["d4"],
      refs: [
        { module: 6, slide: 13 },
        { module: 6, slide: 17 },
      ],
      checks: [
        checksOk[0],
        checksOk[1],
        { label: "Nav aizliegto terminu: validators atrada reālu vietvārdu un to aizstāja", ok: false },
        checksOk[3],
      ],
      history: [
        { version: 1, at: daysAgo(1, 15), by: "AI scenāriju palīgs", note: "Melnraksts izveidots. Validators aizstāja vietvārdu ar vispārīgu aprakstu." },
      ],
    },
    {
      id: "P-102",
      kind: "scenario_story",
      title: "Kolonna: sagatavošana evakuācijai",
      topic: "tacevac-docs",
      createdAt: daysAgo(3, 11),
      createdBy: "AI scenāriju palīgs",
      status: "changes_requested",
      version: 2,
      draft:
        "Kolonna apstājusies meža ceļa malā. Cietušais ir aprūpēts un stabils, nestuves sagatavotas. Tev jāsagatavo cietušais nodošanai medicīnas personālam.",
      decisionIds: ["d5"],
      refs: [
        { module: 1, slide: 16 },
        { module: 2, slide: 9 },
      ],
      checks: checksOk,
      history: [
        { version: 1, at: daysAgo(3, 11), by: "AI scenāriju palīgs", note: "Melnraksts izveidots." },
        { version: 2, at: daysAgo(2, 10), by: "instr-07", note: "Pieprasītas izmaiņas: saīsināt aprakstu, neminēt transportlīdzekļa tipu." },
      ],
    },
    {
      id: "P-101",
      kind: "scenario_story",
      title: "Meža ceļš: ievainojums kājā",
      topic: "cuf-fire",
      createdAt: daysAgo(8, 9),
      createdBy: "AI scenāriju palīgs",
      status: "published",
      version: 2,
      draft:
        "Pēcpusdiena, mitrs mežs. Nodaļa pārvietojas pa meža ceļu, kad no koku līnijas atklāj uguni. Komandas biedrs krīt pāris metrus no tevis.",
      decisionIds: ["d1", "d2", "d3", "d4", "d5"],
      refs: [
        { module: 3, slide: 4 },
        { module: 3, slide: 9 },
        { module: 8, slide: 9 },
        { module: 4, slide: 12 },
        { module: 2, slide: 9 },
      ],
      checks: checksOk,
      history: [
        { version: 1, at: daysAgo(8, 9), by: "AI scenāriju palīgs", note: "Melnraksts izveidots." },
        { version: 2, at: daysAgo(7, 14), by: "instr-07", note: "Apstiprināts un publicēts stāsts. Lēmumi paliek jautājumu bankas melnrakstā." },
      ],
    },
  ];
}

export function seedAudit(): AuditEvent[] {
  return [
    { id: "a-6", at: daysAgo(2, 10), actor: "instr-07", action: "Pieprasīja izmaiņas", target: "P-102 v1" },
    { id: "a-5", at: daysAgo(3, 11), actor: "AI scenāriju palīgs", action: "Izveidoja melnrakstu", target: "P-102 v1" },
    { id: "a-4", at: daysAgo(7, 14), actor: "instr-07", action: "Publicēja", target: "P-101 v2" },
    { id: "a-3", at: daysAgo(7, 14), actor: "instr-07", action: "Apstiprināja", target: "P-101 v2" },
    { id: "a-2", at: daysAgo(8, 9), actor: "AI scenāriju palīgs", action: "Izveidoja melnrakstu", target: "P-101 v1" },
    { id: "a-1", at: daysAgo(10, 8), actor: "admin-01", action: "Piešķīra lomu «instruktors»", target: "instr-07" },
  ];
}

/* ---------- Commander view (proposed analytics contract; demo data) ---------- */

export interface Squad {
  id: string;
  label: string;
  members: number;
  meeting: number;
  refresher: number;
  notAssessed: number;
}

export const SQUADS: Squad[] = [
  { id: "g1", label: "1. vads", members: 28, meeting: 19, refresher: 6, notAssessed: 3 },
  { id: "g2", label: "2. vads", members: 26, meeting: 14, refresher: 9, notAssessed: 3 },
  { id: "g3", label: "3. vads", members: 30, meeting: 22, refresher: 5, notAssessed: 3 },
  { id: "g4", label: "Štāba nodaļa", members: 12, meeting: 9, refresher: 1, notAssessed: 2 },
];

export type Readiness = "Gatavs" | "Jāatkārto" | "Nav novērtēts";

export interface MemberRow {
  id: string;
  squad: string;
  status: Readiness;
  lastActivity: number; // days ago
  overdue: number; // overdue assignments
}

export const MEMBERS: MemberRow[] = [
  { id: "ZS-4821", squad: "1. vads", status: "Jāatkārto", lastActivity: 1, overdue: 0 },
  { id: "ZS-1307", squad: "2. vads", status: "Jāatkārto", lastActivity: 34, overdue: 2 },
  { id: "ZS-5590", squad: "2. vads", status: "Nav novērtēts", lastActivity: 61, overdue: 3 },
  { id: "ZS-2276", squad: "1. vads", status: "Jāatkārto", lastActivity: 12, overdue: 1 },
  { id: "ZS-8812", squad: "3. vads", status: "Jāatkārto", lastActivity: 20, overdue: 1 },
  { id: "ZS-0453", squad: "2. vads", status: "Jāatkārto", lastActivity: 9, overdue: 0 },
  { id: "ZS-7719", squad: "Štāba nodaļa", status: "Nav novērtēts", lastActivity: 45, overdue: 2 },
  { id: "ZS-3048", squad: "3. vads", status: "Jāatkārto", lastActivity: 27, overdue: 1 },
  { id: "ZS-6625", squad: "2. vads", status: "Jāatkārto", lastActivity: 15, overdue: 1 },
];

/** Share of members meeting the criteria, week by week (oldest first). */
export const COMPLETION_TREND = [41, 44, 43, 48, 52, 51, 55, 58, 57, 61, 63, 67];

/* ---------- Instructor analytics (demo data) ---------- */

export const TOPIC_ERRORS: { topic: string; rate: number; attempts: number }[] = [
  { topic: "cuf-tourniquet", rate: 38, attempts: 214 },
  { topic: "tacevac-docs", rate: 31, attempts: 162 },
  { topic: "tfc-march", rate: 24, attempts: 188 },
  { topic: "cuf-airway", rate: 19, attempts: 201 },
  { topic: "ifak", rate: 12, attempts: 96 },
  { topic: "cuf-fire", rate: 9, attempts: 230 },
];

export const ENGAGEMENT = { activeLearners: 74, enrolled: 96, completion: 81, avgSessionMin: 4.6 };

/* ---------- Pilot evaluation (demo data; no real measurements yet) ---------- */

export const PILOT = {
  invited: 120,
  participating: 82,
  weeklyReturn: [0, 71, 64, 58, 55, 54],
  scenarioCompletion: 81,
  pre: 58,
  post: 79,
  retention: [
    { weeks: 0, score: 79 },
    { weeks: 2, score: 76 },
    { weeks: 4, score: 74 },
    { weeks: 6, score: 72 },
    { weeks: 8, score: 71 },
  ],
  reviewLoad: [
    { week: "39. ned.", items: 6, minutes: 7 },
    { week: "40. ned.", items: 9, minutes: 6 },
    { week: "41. ned.", items: 7, minutes: 6 },
    { week: "42. ned.", items: 11, minutes: 5 },
  ],
};
