import { useEffect, useMemo, useRef, useState } from "react";
import { logView } from "../accessStore";
import { logAccess } from "../api";
import { useCourse } from "../courseStore";
import { groupLearners } from "../data/group";
import { companyRoster, type RosterRow, type Status } from "../data/roster";
import { COMPLETION_TREND } from "../data/seed";
import { useLearn } from "../learn";
import { DemoBadge, Icon, LineChart } from "../ui";
import { DeskHead, DeskShell, Kpi } from "./DeskShell";

const COMMANDER = "kmd-02";
const COLORS = { ready: "var(--accent)", refresh: "var(--flag)", none: "var(--surface-3)" };
const STATUS_CLS: Record<Status, string> = { Gatavs: "badge-ok", Jāatkārto: "badge-crit", "Nav sācis": "badge-neutral" };
const ago = (d: number) => (d === 0 ? "šodien" : d === 1 ? "vakar" : `pirms ${d} d.`);
const pctOf = (n: number, t: number) => (t ? Math.round((n / t) * 100) : 0);

/**
 * Commander view: like the instructor's, but for the whole company and status only.
 * Never scores per question, answers, or medical information (ADR-0012).
 */
export default function CommanderPage() {
  const [tab, setTab] = useState("parskats");
  const { course } = useCourse();
  const live = useLearn();
  const roster = useMemo(() => companyRoster(course, live), [course, live]);
  return (
    <DeskShell
      role="Komandieris"
      me={{ id: "kmd-02", role: "Komandieris" }}
      active={tab}
      onNav={setTab}
      nav={[
        { id: "parskats", label: "Rotas gatavība", icon: "shield" },
        { id: "zemessargi", label: "Zemessargi", icon: "users" },
      ]}
    >
      {tab === "parskats" ? <Overview roster={roster} onPeople={() => setTab("zemessargi")} /> : <People roster={roster} />}
    </DeskShell>
  );
}

function Split({ ready, refresh, none, total }: { ready: number; refresh: number; none: number; total: number }) {
  return (
    <span className="split" role="img" aria-label={`Gatavi ${ready}, jāatkārto ${refresh}, nav sākuši ${none}`}>
      <span style={{ width: `${pctOf(ready, total)}%`, background: COLORS.ready }} />
      <span style={{ width: `${pctOf(refresh, total)}%`, background: COLORS.refresh }} />
      <span style={{ width: `${pctOf(none, total)}%`, background: COLORS.none }} />
    </span>
  );
}

const count = (rows: RosterRow[], s: Status) => rows.filter((r) => r.status === s).length;

function Overview({ roster, onPeople }: { roster: RosterRow[]; onPeople: () => void }) {
  const { course } = useCourse();
  const live = useLearn();
  const total = roster.length;
  const ready = count(roster, "Gatavs");
  const refresh = count(roster, "Jāatkārto");
  const none = count(roster, "Nav sācis");
  const squads = [...new Set(roster.map((r) => r.squad))]
    .map((label) => {
      const rows = roster.filter((r) => r.squad === label);
      return { label, total: rows.length, ready: count(rows, "Gatavs"), refresh: count(rows, "Jāatkārto"), none: count(rows, "Nav sācis") };
    })
    .sort((a, b) => a.ready / a.total - b.ready / b.total);
  const weakest = squads[0];

  // Topic level only: which lessons the company gets wrong most, never who.
  const byLesson = new Map<string, number>();
  for (const l of groupLearners(course, live))
    for (const t of Object.values(l.tests)) for (const a of t.answers ?? []) if (!a.ok) byLesson.set(a.lesson, (byLesson.get(a.lesson) ?? 0) + 1);
  const topLesson = [...byLesson.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
  const topTitle = course.flatMap((m) => m.lessons).find((l) => l.id === topLesson)?.title;
  const first = COMPLETION_TREND[0];
  const last = COMPLETION_TREND[COMPLETION_TREND.length - 1];

  return (
    <>
      <DeskHead title="Rotas gatavība" sub={`1. kājnieku rota (demo) · ${total} zemessargi · tikai statuss, bez atbildēm`} right={<DemoBadge />} />
      <div className="kpis" style={{ marginBottom: "1.5rem" }}>
        <Kpi label="Gatavi" value={`${pctOf(ready, total)}%`} note={`${ready} no ${total}`} tone="ok" />
        <Kpi label="Jāatkārto" value={`${pctOf(refresh, total)}%`} note={`${refresh} zemessargi`} />
        <Kpi label="Nav sākuši" value={`${pctOf(none, total)}%`} note={`${none} zemessargi`} />
        <Kpi label="12 nedēļās" value={`+${last - first} pp`} note={`${first}% → ${last}% gatavi`} />
      </div>

      <div className="row-between" style={{ marginBottom: "0.6rem" }}>
        <h2>Pa vadiem</h2>
        <span className="small muted">Augšā vads, kuram vajag vairāk atbalsta</span>
      </div>
      <div className="table-wrap panel-table" style={{ marginBottom: "1.5rem" }}>
        <table>
          <thead>
            <tr>
              <th>Vads</th>
              <th>Gatavi</th>
              <th>Sadalījums</th>
              <th>Jāatkārto</th>
              <th>Nav sākuši</th>
            </tr>
          </thead>
          <tbody>
            {squads.map((s) => {
              const p = pctOf(s.ready, s.total);
              return (
                <tr key={s.label} className={p < 60 ? "row-flag" : ""}>
                  <td>{s.label}</td>
                  <td className="mono" style={{ color: p >= 70 ? "var(--accent)" : "var(--flag)" }}>
                    {p}% <span className="muted">· {s.ready} no {s.total}</span>
                  </td>
                  <td style={{ minWidth: 160 }}>
                    <Split ready={s.ready} refresh={s.refresh} none={s.none} total={s.total} />
                  </td>
                  <td className="mono">{s.refresh}</td>
                  <td className="mono">{s.none}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="grid-2" style={{ alignItems: "start" }}>
        <section className="panel-box">
          <h2>Ko ieteicams darīt</h2>
          <ol className="plain-list">
            <li>
              <span className="grow">
                Ieplānot atkārtošanas nodarbību {weakest.label.replace(/vads$/, "vadam").replace(/nodaļa$/, "nodaļai")}
                <small>Gatavi tikai {pctOf(weakest.ready, weakest.total)}%</small>
              </span>
            </li>
            {topTitle && (
              <li>
                <span className="grow">
                  Pārrunāt tēmu «{topTitle}»
                  <small>Tajā rotā visbiežāk kļūdās</small>
                </span>
              </li>
            )}
            <li>
              <span className="grow">
                Atgādināt {none} zemessargiem sākt mācības
                <small>Vēl nav sākuši</small>
              </span>
            </li>
          </ol>
          <button type="button" className="btn btn-secondary btn-sm" style={{ justifySelf: "start" }} onClick={onPeople}>
            <Icon name="users" size={14} /> Skatīt zemessargus
          </button>
        </section>
        <section className="panel-box">
          <h2>Kā mainās gatavība</h2>
          <LineChart points={COMPLETION_TREND} labels={COMPLETION_TREND.map((_, i) => (i === 11 ? "šonedēļ" : i % 3 === 0 ? `pirms ${11 - i} ned.` : ""))} height={180} min={0} max={100} />
        </section>
      </div>

      <p className="tiny faint" style={{ marginTop: "1rem" }}>
        Dati paredzēti tikai mācību plānošanai, ne disciplinārām darbībām. Gatavība nozīmē nokārtotus testus lietotnē, ne pārbaudītas praktiskās prasmes.
      </p>
    </>
  );
}

/** Everyone in the company with their status; same filters as the instructor overview. Opening it is logged. */
function People({ roster }: { roster: RosterRow[] }) {
  const [squad, setSquad] = useState("");
  const [status, setStatus] = useState<Status | "">("");
  const [query, setQuery] = useState("");
  const logged = useRef(false);
  useEffect(() => {
    if (!logged.current) {
      logged.current = true;
      logAccess(COMMANDER, "1. kājnieku rota (demo)");
      logView(COMMANDER, "1. kājnieku rota · zemessargu saraksts");
    }
  }, []);

  const squads = [...new Set(roster.map((r) => r.squad))].sort();
  const inSquad = roster.filter((r) => !squad || r.squad === squad);
  const order: Record<Status, number> = { Jāatkārto: 0, "Nav sācis": 1, Gatavs: 2 };
  const rows = inSquad
    .filter((r) => (!status || r.status === status) && (!query.trim() || r.id.toLowerCase().includes(query.trim().toLowerCase())))
    .sort((a, b) => order[a.status] - order[b.status] || b.lastActive - a.lastActive);

  return (
    <>
      <DeskHead title="Zemessargi" sub="Kods, vads un statuss. Atbildes, rezultātus pa jautājumiem un veselības informāciju komandieris neredz." />
      <div className="filters" role="search">
        <select value={squad} onChange={(e) => setSquad(e.target.value)} aria-label="Vads">
          <option value="">Visi vadi</option>
          {squads.map((q) => (
            <option key={q}>{q}</option>
          ))}
        </select>
        <div className="chips" role="group" aria-label="Statuss">
          <button type="button" className={!status ? "on" : ""} onClick={() => setStatus("")}>
            Visi <span className="mono">{inSquad.length}</span>
          </button>
          {(["Jāatkārto", "Nav sācis", "Gatavs"] as Status[]).map((s) => (
            <button key={s} type="button" className={status === s ? "on" : ""} onClick={() => setStatus(status === s ? "" : s)}>
              {s === "Nav sācis" ? "Nav sākuši" : s === "Gatavs" ? "Gatavi" : s} <span className="mono">{count(inSquad, s)}</span>
            </button>
          ))}
        </div>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Meklēt kodu" aria-label="Meklēt kodu" />
      </div>

      <div className="row-between" style={{ marginBottom: "0.6rem" }}>
        <h2>Zemessargi · {rows.length}</h2>
        <span className="small muted">Augšā tie, kam jāatkārto</span>
      </div>
      <div className="table-wrap panel-table">
        <table>
          <thead>
            <tr>
              <th>Kods</th>
              <th>Vads</th>
              <th>Statuss</th>
              <th>Moduļi nokārtoti</th>
              <th>Scenāriji</th>
              <th>Aktīvs</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className={r.status === "Jāatkārto" ? "row-flag" : ""}>
                <td className="mono">{r.id}</td>
                <td className="muted">{r.squad}</td>
                <td>
                  <span className={`badge ${STATUS_CLS[r.status]}`}>{r.status === "Nav sācis" ? "Nav sācis" : r.status}</span>
                </td>
                <td className="mono">
                  {r.modulesDone}/{r.modules}
                </td>
                <td className="mono">{r.scenarios || "—"}</td>
                <td className="muted">{ago(r.lastActive)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <p className="small muted" style={{ padding: "1rem" }}>Neviens neatbilst filtriem.</p>}
      </div>
      <p className="tiny faint" style={{ marginTop: "0.75rem" }}>
        Šī saraksta atvēršana ir pierakstīta darbību vēsturē. Kodu ar vārdu sasaista tikai vienības personāla sistēmā.
      </p>
    </>
  );
}
