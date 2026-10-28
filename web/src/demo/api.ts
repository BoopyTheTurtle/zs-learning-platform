import { useSyncExternalStore } from "react";
import { SCENARIO, topicOf } from "./data/content";
import { DEMO_PROFILE, SEED_MINUTES_BY_DAY, seedAttempts, seedAudit, seedProposals } from "./data/seed";
import type { Answer, Attempt, AuditEvent, Profile, Proposal, SlideRef } from "./data/types";

/*
 * Simulated services for the demo. Each function names the endpoint that replaces it, so the
 * screens switch to core and knowledge by swapping this file. Nothing leaves the browser.
 * State lives in localStorage on this device only, as a demo convenience.
 */

interface Db {
  profile: Profile | null;
  attempts: Attempt[];
  minutesByDay: number[];
  proposals: Proposal[];
  audit: AuditEvent[];
  offline: boolean;
  pendingSync: number;
  lastSync: string;
  /** Learner questions the tutor handed to an instructor. */
  escalated: number;
}

const KEY = "zs.demo.v1";

function fresh(withProfile: boolean): Db {
  return {
    profile: withProfile ? DEMO_PROFILE : null,
    attempts: withProfile ? seedAttempts() : [],
    minutesByDay: withProfile ? [...SEED_MINUTES_BY_DAY] : [0, 0, 0, 0, 0, 0, 0],
    proposals: seedProposals(),
    audit: seedAudit(),
    offline: false,
    pendingSync: 0,
    lastSync: new Date().toISOString(),
    escalated: 0,
  };
}

function load(): Db {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return { ...fresh(true), ...(JSON.parse(raw) as Partial<Db>) };
  } catch {
    // Storage blocked or corrupt: start from the seed.
  }
  return fresh(true);
}

let db: Db = load();
const listeners = new Set<() => void>();

function commit(next: Partial<Db>): void {
  db = { ...db, ...next };
  try {
    localStorage.setItem(KEY, JSON.stringify(db));
  } catch {
    // The demo still works for this page view.
  }
  listeners.forEach((l) => l());
}

export function useDb(): Db {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => db,
  );
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Demo control: start over, with the prepared profile or from onboarding. */
export function resetDemo(withProfile: boolean): void {
  try {
    sessionStorage.removeItem("zs.demo.run");
  } catch {
    // Nothing saved.
  }
  db = fresh(withProfile);
  commit({});
}

function audit(actor: string, action: string, target: string): AuditEvent[] {
  const event = { id: `a-${Date.now()}`, at: new Date().toISOString(), actor, action, target };
  return [event, ...db.audit];
}

/* ---------- core (contracts/core.openapi.yaml) ---------- */

/** Proposed: PUT /v1/learners/{id}/profile. Nickname stays on the device (ADR-0012). */
export async function saveProfile(profile: Profile): Promise<void> {
  await wait(250);
  commit({ profile });
}

/** Proposed: POST /v1/attempts (xAPI "answered"). Queued while offline. */
export function recordAttempt(attempt: Attempt, minutes = 1): void {
  const minutesByDay = [...db.minutesByDay];
  minutesByDay[6] += minutes;
  commit({
    attempts: [...db.attempts, attempt],
    minutesByDay,
    pendingSync: db.offline ? db.pendingSync + 1 : 0,
  });
}

export function setOffline(offline: boolean): void {
  commit({ offline, pendingSync: offline ? db.pendingSync : 0, lastSync: offline ? db.lastSync : new Date().toISOString() });
}

/** GET /v1/proposals */
export async function listProposals(): Promise<Proposal[]> {
  await wait(150);
  return db.proposals;
}

const INSTRUCTOR = "instr-07";

function updateProposal(id: string, change: (p: Proposal) => Proposal, action: string): void {
  const before = db.proposals.find((p) => p.id === id);
  if (!before) return;
  const after = change(before);
  commit({
    proposals: db.proposals.map((p) => (p.id === id ? after : p)),
    audit: audit(INSTRUCTOR, action, `${id} v${after.version}`),
  });
}

/** POST /v1/proposals/{id}/approve — a human instructor only; logged. */
export async function approveProposal(id: string, note: string): Promise<void> {
  await wait(200);
  updateProposal(
    id,
    (p) => ({
      ...p,
      status: "approved",
      history: [...p.history, { version: p.version, at: new Date().toISOString(), by: INSTRUCTOR, note: note || "Apstiprināts." }],
    }),
    "Apstiprināja",
  );
}

/** POST /v1/proposals/{id}/reject */
export async function rejectProposal(id: string, note: string): Promise<void> {
  await wait(200);
  updateProposal(
    id,
    (p) => ({
      ...p,
      status: "rejected",
      history: [...p.history, { version: p.version, at: new Date().toISOString(), by: INSTRUCTOR, note: note || "Noraidīts." }],
    }),
    "Noraidīja",
  );
}

/** Proposed: POST /v1/proposals/{id}/request-changes (not in the contract yet). */
export async function requestChanges(id: string, note: string): Promise<void> {
  await wait(200);
  updateProposal(
    id,
    (p) => ({
      ...p,
      status: "changes_requested",
      history: [...p.history, { version: p.version, at: new Date().toISOString(), by: INSTRUCTOR, note }],
    }),
    "Pieprasīja izmaiņas",
  );
}

/** Proposed: POST /v1/proposals/{id}/publish. Refuses anything a human has not approved. */
export async function publishProposal(id: string): Promise<void> {
  await wait(200);
  const p = db.proposals.find((x) => x.id === id);
  if (!p || p.status !== "approved") throw new Error("Publicēt var tikai apstiprinātu materiālu.");
  updateProposal(
    id,
    (x) => ({ ...x, status: "published", history: [...x.history, { version: x.version, at: new Date().toISOString(), by: INSTRUCTOR, note: "Publicēts kursantiem." }] }),
    "Publicēja",
  );
}

/** Every view of person-level data is logged (ADR-0012: dashboards are restricted information). */
export function logAccess(actor: string, target: string): void {
  commit({ audit: audit(actor, "Atvēra personu līmeņa statusu", target) });
}

/* ---------- knowledge (contracts/knowledge.openapi.yaml, POST /v1/answer) ---------- */

interface Passage {
  keys: string[];
  text: string;
  quotes: { text: string; ref: SlideRef }[];
}

/** The approved passages the simulated assistant may quote; it composes nothing else. */
const PASSAGES: Passage[] = [
  {
    keys: ["žņaug", "znaug", "turniket", "asiņo", "asino"],
    text: "Par žņauga uzlikšanu mācību materiālā teikts:",
    quotes: [
      { text: "Ja asiņošana ir dzīvībai bīstama, taktisko žņaugu uzliec «augstu un cieši» virs ievainojuma.", ref: { module: 3, slide: 9 } },
      { text: "Nelieto improvizētos žņaugus!", ref: { module: 6, slide: 22 } },
    ],
  },
  {
    keys: ["march", "paws", "secīb", "secib", "prioritāt", "prioritat"],
    text: "MARCH PAWS secība mācību materiālā:",
    quotes: [
      { text: "M — masīva asiņošana, A — elpceļu caurlaidība, R — elpošana, C — cirkulācija, H — hipotermija / galvas traumas.", ref: { module: 4, slide: 9 } },
      { text: "#1 Masīva (dzīvībai bīstama) asiņošana.", ref: { module: 4, slide: 12 } },
    ],
  },
  {
    keys: ["elpceļ", "elpcel", "elpoš", "elpos"],
    text: "Par elpceļiem un elpošanu ugunsdarbības zonā:",
    quotes: [{ text: "Ugunsdarbības zonā elpceļu un elpošanas traucējumus neaprūpē.", ref: { module: 8, slide: 9 } }],
  },
  {
    keys: ["uguns", "pretugun", "aizseg", "cuf", "skrien", "pirmais", "vispirms"],
    text: "Par rīcību ugunsdarbības zonā:",
    quotes: [
      { text: "Atbildi ar pretuguni un ieņem aizsegu.", ref: { module: 3, slide: 4 } },
      { text: "Nekad nemēģini glābt cietušo līdz nav iegūts uguns pārspēks.", ref: { module: 3, slide: 4 } },
    ],
  },
  {
    keys: ["mist", "kart", "evaku", "9-line", "9 line", "ziņojum", "zinojum", "dokument"],
    text: "Par dokumentēšanu un evakuāciju:",
    quotes: [
      { text: "Cietušā karte: forma visu cietušā ievainojumu un cietušajam sniegtās palīdzības dokumentēšanai, kas tiek aizpildīta pirms cietušā evakuācijas.", ref: { module: 2, slide: 9 } },
      { text: "MIST: ievainojuma mehānisms, ievainojumi, simptomi, aprūpe; Latvijā papildus A (cietušā vecums) un T (ievainojuma laiks).", ref: { module: 1, slide: 16 } },
    ],
  },
  {
    keys: ["ifak", "ekipēj", "ekipej", "komplekt", "soma"],
    text: "Par medicīnisko ekipējumu:",
    quotes: [{ text: "Individuālais paplašinātās pirmās palīdzības komplekts (IFAK). Izpēti individuālā un savas vienības izdotā komplekta saturu!", ref: { module: 2, slide: 3 } }],
  },
];

/** Medic-level topics: the assistant refuses and hands over to an instructor (ADR-0011 tier rule). */
const MEDIC_LEVEL = ["deva", "devu", "medikament", "zāles", "zales", "morfij", "antibiot", "adat", "punkcij", "dekompres", "intraven"];

export async function askAssistant(question: string): Promise<Answer> {
  await wait(900);
  const q = question.toLowerCase();
  if (MEDIC_LEVEL.some((k) => q.includes(k))) {
    return {
      refused: true,
      reason: "medic_level",
      text: "Šis jautājums skar medikamentus vai medicīniskas procedūras, par kurām karavīra glābēja līmenī es neatbildu. Jautājumu var nodot instruktoram.",
      quotes: [],
    };
  }
  const hit = PASSAGES.find((p) => p.keys.some((k) => q.includes(k)));
  if (!hit) {
    return {
      refused: true,
      reason: "no_source",
      text: "Apstiprinātajos mācību materiālos neatradu informāciju, kas atbild uz šo jautājumu. Neatbildēšu no galvas. Jautājumu var nodot instruktoram.",
      quotes: [],
    };
  }
  return { refused: false, text: hit.text, quotes: hit.quotes };
}

/** POST /v1/answer scoped to one scenario decision: quotes that decision's source and nothing else. */
export async function askAboutDecision(decisionId: string): Promise<Answer> {
  await wait(900);
  const d = SCENARIO.decisions.find((x) => x.id === decisionId);
  if (!d) return { refused: true, reason: "no_source", text: "Šim lēmumam avots nav atrasts.", quotes: [] };
  return {
    refused: false,
    text: "Šis lēmums balstās uz mācību materiālu. Avotā teikts:",
    quotes: [{ text: d.quote, ref: d.ref }],
  };
}

/** Proposed: POST /v1/proposals with kind "learner_question". It waits for an instructor. */
export async function escalateQuestion(question: string): Promise<void> {
  await wait(300);
  const id = `P-${105 + db.escalated}`;
  const proposal: Proposal = {
    id,
    kind: "learner_question",
    title: `Kursanta jautājums: «${question.slice(0, 60)}»`,
    topic: "principles",
    createdAt: new Date().toISOString(),
    createdBy: "AI instruktors (nodots)",
    status: "draft",
    version: 1,
    draft: question,
    decisionIds: [],
    refs: [],
    checks: [{ label: "Apstiprinātā avotā atbilde nav atrasta", ok: false }],
    history: [{ version: 1, at: new Date().toISOString(), by: "AI instruktors", note: "Nodots instruktoram: avotos atbildes nav." }],
  };
  commit({
    proposals: [proposal, ...db.proposals],
    escalated: db.escalated + 1,
    audit: audit("AI instruktors", "Nodeva jautājumu instruktoram", id),
  });
}

/* ---------- derived views (rule engine R1/R7, SPEC section 7) ---------- */

export interface TopicStat {
  topic: string;
  attempts: number;
  errors: number;
}

export function topicStats(attempts: Attempt[]): TopicStat[] {
  const map = new Map<string, TopicStat>();
  for (const a of attempts) {
    const s = map.get(a.topic) ?? { topic: a.topic, attempts: 0, errors: 0 };
    s.attempts += 1;
    if (!a.correct) s.errors += 1;
    map.set(a.topic, s);
  }
  return [...map.values()];
}

/** R7: a topic missed twice or more joins the weak list. */
export function weakTopics(attempts: Attempt[]): TopicStat[] {
  return topicStats(attempts)
    .filter((s) => s.errors >= 2)
    .sort((a, b) => b.errors / b.attempts - a.errors / a.attempts);
}

export type ReadinessStatus = "Gatavs" | "Jāatkārto" | "Nav novērtēts";

/**
 * Demo criterion after SPEC R1: knowledge checks at 80% or more and no weak topic. Scenario play
 * itself is never graded (ADR-0011); its misses only feed learner suggestions.
 */
export function readiness(profile: Profile | null, attempts: Attempt[]): ReadinessStatus {
  if (!profile?.baseline) return "Nav novērtēts";
  const checks = attempts.filter((a) => a.kind === "check");
  const score = checks.length ? checks.filter((a) => a.correct).length / checks.length : profile.baseline.correct / profile.baseline.total;
  return score >= 0.8 && weakTopics(attempts).length === 0 ? "Gatavs" : "Jāatkārto";
}

export function streak(minutesByDay: number[]): number {
  let n = 0;
  for (let i = minutesByDay.length - 1; i >= 0; i--) {
    if (minutesByDay[i] > 0) n++;
    else if (i === minutesByDay.length - 1) continue;
    else break;
  }
  return n;
}

export function nextTopic(attempts: Attempt[]): string {
  return weakTopics(attempts)[0]?.topic ?? "tfc-march";
}

export function decisionsFor(topic: string | null) {
  if (!topic) return SCENARIO.decisions;
  const own = SCENARIO.decisions.filter((d) => d.topic === topic);
  return own.length ? own : SCENARIO.decisions;
}

export { topicOf };
