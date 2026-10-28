import { useSyncExternalStore } from "react";

/*
 * Who may see which data, for which unit, and until when. An administrator grants, extends and
 * revokes access; staff can request it. Every change is logged and cannot be edited.
 * The administrator manages access but does not see learners' answers (separation of duties).
 * Proposed: core /v1/access (grants, requests, log) replaces this.
 */

export type Level = 1 | 2 | 3 | 4;

export const LEVELS: Record<Level, { name: string; short: string; sees: string }> = {
  1: { name: "Kopsavilkums", short: "L1", sees: "Tikai kopējie skaitļi, bez personām" },
  2: { name: "Statuss pa personām", short: "L2", sees: "Kods, vads, statuss, aktivitāte. Bez atbildēm" },
  3: { name: "Atbildes un rezultāti", short: "L3", sees: "Savas grupas atbildes, kļūdas, AI jautājumi" },
  4: { name: "Piekļuvju pārvaldība", short: "L4", sees: "Piešķir un atsauc piekļuves. Mācību atbildes neredz" },
};

export type Role = "Instruktors" | "Komandieris" | "Rādītāju skatītājs" | "Administrators";

export const ROLE_LEVEL: Record<Role, Level> = { "Rādītāju skatītājs": 1, Komandieris: 2, Instruktors: 3, Administrators: 4 };

export interface Grant {
  id: string;
  who: string;
  role: Role;
  scope: string;
  level: Level;
  from: string; // YYYY-MM-DD
  to: string;
  grantedBy: string;
  reason: string;
  revoked?: string;
}

export interface Request {
  id: string;
  who: string;
  role: Role;
  scope: string;
  level: Level;
  date: string;
  reason: string;
}

export interface AccessEvent {
  id: string;
  date: string;
  actor: string;
  action: string;
  target: string;
}

export interface Access {
  grants: Grant[];
  requests: Request[];
  log: AccessEvent[];
}

export const ADMIN_ID = "ADM-01";
const KEY = "zs.demo.access.v1";
const day = (n: number) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
export const today = () => day(0);
const lv = (d: string) => d.split("-").reverse().join(".");

function seed(): Access {
  return {
    grants: [
      { id: "g1", who: "I-07", role: "Instruktors", scope: "1. kājnieku rota", level: 3, from: day(-60), to: day(30), grantedBy: ADMIN_ID, reason: "Rotas TCCC instruktors" },
      { id: "g2", who: "kmd-02", role: "Komandieris", scope: "1. kājnieku rota", level: 2, from: day(-120), to: day(5), grantedBy: ADMIN_ID, reason: "Rotas komandieris" },
      { id: "g3", who: "I-03", role: "Instruktors", scope: "2. vads", level: 3, from: day(-20), to: day(70), grantedBy: ADMIN_ID, reason: "Vada instruktors pilota laikā" },
      { id: "g4", who: "AM-11", role: "Rādītāju skatītājs", scope: "Pilots", level: 1, from: day(-30), to: day(60), grantedBy: ADMIN_ID, reason: "Pilota novērtēšana" },
      { id: "g5", who: "I-12", role: "Instruktors", scope: "3. vads", level: 3, from: day(-200), to: day(-14), grantedBy: ADMIN_ID, reason: "Iepriekšējais kurss" },
      { id: "g6", who: ADMIN_ID, role: "Administrators", scope: "Platforma", level: 4, from: day(-365), to: day(180), grantedBy: "Drošības dienests", reason: "Platformas administrators" },
    ],
    requests: [
      { id: "r1", who: "kmd-04", role: "Komandieris", scope: "Štāba nodaļa", level: 2, date: day(-1), reason: "Jauns nodaļas komandieris" },
      { id: "r2", who: "I-07", role: "Instruktors", scope: "2. vads", level: 3, date: day(0), reason: "Aizvieto I-03 atvaļinājuma laikā" },
    ],
    log: [
      { id: "l1", date: day(-14), actor: "sistēma", action: "Piekļuve beidzās", target: "I-12 · 3. vads · L3" },
      { id: "l2", date: day(-20), actor: ADMIN_ID, action: "Piešķirta piekļuve", target: "I-03 · 2. vads · L3 · līdz " + lv(day(70)) },
      { id: "l3", date: day(-30), actor: ADMIN_ID, action: "Piešķirta piekļuve", target: "AM-11 · Pilots · L1 · līdz " + lv(day(60)) },
    ],
  };
}

function load(): Access {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw) as Access;
  } catch {
    // Storage blocked or corrupt: start from the seed.
  }
  return seed();
}

let state = load();
const listeners = new Set<() => void>();

function save(next: Access) {
  state = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    // The demo still works for this page view.
  }
  listeners.forEach((l) => l());
}

export function useAccess(): Access {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

const event = (actor: string, action: string, target: string): AccessEvent => ({ id: `l-${Date.now()}-${Math.random()}`, date: today(), actor, action, target });

export type GrantState = "Aktīva" | "Beidzas drīz" | "Beigusies" | "Atsaukta";

export function grantState(g: Grant): GrantState {
  if (g.revoked) return "Atsaukta";
  if (g.to < today()) return "Beigusies";
  if (g.to <= day(7)) return "Beidzas drīz";
  return "Aktīva";
}

export function activeGrant(who: string): Grant | undefined {
  return state.grants.find((g) => g.who === who && (grantState(g) === "Aktīva" || grantState(g) === "Beidzas drīz"));
}

export function approveRequest(id: string, days: number): void {
  const r = state.requests.find((x) => x.id === id);
  if (!r) return;
  const g: Grant = { id: `g-${Date.now()}`, who: r.who, role: r.role, scope: r.scope, level: r.level, from: today(), to: day(days), grantedBy: ADMIN_ID, reason: r.reason };
  save({
    grants: [g, ...state.grants],
    requests: state.requests.filter((x) => x.id !== id),
    log: [event(ADMIN_ID, "Piešķirta piekļuve", `${r.who} · ${r.scope} · ${LEVELS[r.level].short} · līdz ${lv(g.to)}`), ...state.log],
  });
}

export function denyRequest(id: string): void {
  const r = state.requests.find((x) => x.id === id);
  if (!r) return;
  save({ ...state, requests: state.requests.filter((x) => x.id !== id), log: [event(ADMIN_ID, "Pieprasījums noraidīts", `${r.who} · ${r.scope} · ${LEVELS[r.level].short}`), ...state.log] });
}

export function revoke(id: string): void {
  const g = state.grants.find((x) => x.id === id);
  if (!g) return;
  save({
    ...state,
    grants: state.grants.map((x) => (x.id === id ? { ...x, revoked: today() } : x)),
    log: [event(ADMIN_ID, "Piekļuve atsaukta", `${g.who} · ${g.scope} · ${LEVELS[g.level].short}`), ...state.log],
  });
}

export function extend(id: string, days: number): void {
  const g = state.grants.find((x) => x.id === id);
  if (!g) return;
  const base = g.to < today() ? today() : g.to;
  const to = new Date(new Date(base).getTime() + days * 864e5).toISOString().slice(0, 10);
  save({
    ...state,
    grants: state.grants.map((x) => (x.id === id ? { ...x, to, revoked: undefined } : x)),
    log: [event(ADMIN_ID, "Piekļuve pagarināta", `${g.who} · ${g.scope} · līdz ${lv(to)}`), ...state.log],
  });
}

export function requestAccess(r: Omit<Request, "id" | "date">): void {
  save({
    ...state,
    requests: [{ ...r, id: `r-${Date.now()}`, date: today() }, ...state.requests],
    log: [event(r.who, "Pieprasīta piekļuve", `${r.scope} · ${LEVELS[r.level].short}`), ...state.log],
  });
}

export function logView(actor: string, target: string): void {
  save({ ...state, log: [event(actor, "Atvēra personu datus", target), ...state.log] });
}
