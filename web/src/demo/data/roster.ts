import type { CourseModule } from "./course";
import { groupLearners } from "./group";
import { SQUADS } from "./seed";
import { PASS, type Learn } from "../learn";

/*
 * The whole company as the commander sees it: status per person, never answers or scores per question.
 * The instructor's group appears here with its real status; the rest is generated to match the platoon sizes.
 * Proposed: core /v1/units/{id}/readiness replaces this.
 */

export type Status = "Gatavs" | "Jāatkārto" | "Nav sācis";

export interface RosterRow {
  id: string;
  squad: string;
  status: Status;
  modulesDone: number; // module tests passed
  modules: number;
  scenarios: number;
  lastActive: number; // days ago
}

function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return Math.abs(h);
}

export function companyRoster(course: CourseModule[], live: Learn): RosterRow[] {
  const modules = course.length;
  const known: RosterRow[] = groupLearners(course, live).map((l) => {
    const tests = Object.values(l.tests);
    const passed = tests.filter((t) => t.pct >= PASS).length;
    const status: Status = tests.length === 0 && l.runs.length === 0 ? "Nav sācis" : tests.some((t) => t.pct < PASS) || l.runs.some((r) => r.pct < PASS) ? "Jāatkārto" : passed === modules ? "Gatavs" : "Jāatkārto";
    return { id: l.id, squad: l.squad, status, modulesDone: passed, modules, scenarios: l.runs.length, lastActive: l.lastActive };
  });

  const rows: RosterRow[] = [...known];
  for (const s of SQUADS) {
    const have = known.filter((k) => k.squad === s.label);
    const need = { Gatavs: s.meeting, Jāatkārto: s.refresher, "Nav sācis": s.notAssessed } as Record<Status, number>;
    for (const k of have) need[k.status] = Math.max(0, need[k.status] - 1);
    for (const status of ["Gatavs", "Jāatkārto", "Nav sācis"] as Status[]) {
      for (let i = 0; i < need[status]; i++) {
        const h = hash(`${s.id}-${status}-${i}`);
        const id = `ZS-${String(1000 + (h % 9000)).padStart(4, "0")}`;
        rows.push({
          id: rows.some((r) => r.id === id) ? `ZS-${String(1000 + ((h >> 8) % 9000))}` : id,
          squad: s.label,
          status,
          modulesDone: status === "Gatavs" ? modules : status === "Jāatkārto" ? h % modules : 0,
          modules,
          scenarios: status === "Nav sācis" ? 0 : (h >> 4) % 3,
          lastActive: status === "Nav sācis" ? 20 + (h % 40) : (h >> 6) % 14,
        });
      }
    }
  }
  return rows;
}
