import { useMemo, useState } from "react";
import { logView } from "../accessStore";
import { useCourse } from "../courseStore";
import { SCENARIOS } from "../data/course";
import { groupLearners, type LearnerView } from "../data/group";
import { PASS, useLearn } from "../learn";
import { DemoBadge } from "../ui";
import { DeskHead, Kpi } from "./DeskShell";

const avg = (xs: number[]) => (xs.length ? Math.round(xs.reduce((a, b) => a + b, 0) / xs.length) : null);
const pctColor = (p: number | null | undefined) => (p === null || p === undefined ? "var(--faint)" : p >= PASS ? "var(--accent)" : "var(--flag)");
const fmtPct = (p: number | null) => (p === null ? "—" : `${p}%`);
const ago = (d: number) => (d === 0 ? "šodien" : d === 1 ? "vakar" : `pirms ${d} d.`);

/** Instructor overview: the whole group at a glance, then any learner by pseudonym. */
export default function InstructorOverview() {
  const { course, lessons } = useCourse();
  const live = useLearn();
  const all = useMemo(() => groupLearners(course, live), [course, live]);
  const [open, setOpen] = useState<string | null>(null);
  const [squad, setSquad] = useState("");
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const person = all.find((g) => g.id === open);
  if (person) return <LearnerDetail l={person} onBack={() => setOpen(null)} />;
  const openPerson = (id: string) => {
    logView("I-07", `${id} · atbildes un kļūdas`);
    setOpen(id);
  };

  const squads = [...new Set(all.map((l) => l.squad))].sort();
  const needsReview = (l: LearnerView) => Object.values(l.tests).some((t) => t.pct < PASS) || l.runs.some((r) => r.pct < PASS);
  const noTests = (l: LearnerView) => Object.keys(l.tests).length === 0;
  const STATUS_FILTERS: Record<string, { label: string; test: (l: LearnerView) => boolean }> = {
    review: { label: "Jāatkārto", test: needsReview },
    notests: { label: "Bez testiem", test: noTests },
    inactive: { label: "Neaktīvi 7+ d.", test: (l) => l.lastActive >= 7 },
    unanswered: { label: "AI bez atbildes", test: (l) => l.asks.some((a) => !a.answered) },
  };
  // Every number and list below follows the filters.
  const group = all.filter(
    (l) => (!squad || l.squad === squad) && (!status || STATUS_FILTERS[status].test(l)) && (!query.trim() || l.id.toLowerCase().includes(query.trim().toLowerCase())),
  );

  const readPct = (l: LearnerView) => Math.round((l.read.filter((id) => lessons.some((x) => x.id === id)).length / lessons.length) * 100);
  const testAvg = (l: LearnerView) => avg(course.map((m) => l.tests[m.n]?.pct).filter((p): p is number => p !== undefined));
  const runAvg = (l: LearnerView) => avg(l.runs.map((r) => r.pct));

  // Default order: who needs help first (needs review, then lowest test average, then longest inactive).
  const rank = (l: LearnerView) => [needsReview(l) ? 0 : noTests(l) ? 1 : 2, testAvg(l) ?? -1, -l.lastActive] as const;
  const sorted = [...group].sort((x, y) => {
    const a = rank(x), b = rank(y);
    return a[0] - b[0] || a[1] - b[1] || a[2] - b[2];
  });

  // Most missed questions across the group.
  const misses = new Map<string, { q: string; lesson: string; wrong: number; total: number }>();
  for (const l of group)
    for (const t of Object.values(l.tests))
      for (const a of t.answers ?? []) {
        const e = misses.get(a.q) ?? { q: a.q, lesson: a.lesson, wrong: 0, total: 0 };
        e.total++;
        if (!a.ok) e.wrong++;
        misses.set(a.q, e);
      }
  const topMisses = [...misses.values()].filter((m) => m.wrong > 0 && m.total >= 3).sort((a, b) => b.wrong / b.total - a.wrong / a.total).slice(0, 6);

  const asked = new Map<string, { q: string; n: number; answered: boolean }>();
  for (const l of group) for (const a of l.asks) asked.set(a.q, { q: a.q, n: (asked.get(a.q)?.n ?? 0) + 1, answered: a.answered });
  const topAsked = [...asked.values()].sort((a, b) => Number(a.answered) - Number(b.answered) || b.n - a.n);

  return (
    <>
      <DeskHead title="Pārskats instruktoram" sub={`1. kājnieku rota (demo) · ${all.length} zemessargi · tikai pseidonīmi`} right={<DemoBadge>Demo grupa · ZS-4821 ir tava ierīce</DemoBadge>} />
      <div className="filters" role="search">
        <select value={squad} onChange={(e) => setSquad(e.target.value)} aria-label="Vads">
          <option value="">Visi vadi</option>
          {squads.map((q) => (
            <option key={q}>{q}</option>
          ))}
        </select>
        <div className="chips" role="group" aria-label="Statuss">
          <button type="button" className={!status ? "on" : ""} onClick={() => setStatus("")}>
            Visi
          </button>
          {Object.entries(STATUS_FILTERS).map(([k, f]) => {
            const n = all.filter((l) => (!squad || l.squad === squad) && f.test(l)).length;
            return (
              <button key={k} type="button" className={status === k ? "on" : ""} onClick={() => setStatus(status === k ? "" : k)} disabled={!n}>
                {f.label} <span className="mono">{n}</span>
              </button>
            );
          })}
        </div>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Meklēt kodu" aria-label="Meklēt kodu" />
      </div>
      <div className="kpis" style={{ marginBottom: "1.5rem" }}>
        <Kpi label="Viela izlasīta" value={group.length ? `${avg(group.map(readPct))}%` : "—"} note={`vidēji · ${group.length} zemessargi`} />
        <Kpi label="Moduļu testi" value={fmtPct(avg(group.map(testAvg).filter((p): p is number => p !== null)))} note={`kārtojuši ${group.filter((l) => !noTests(l)).length} no ${group.length}`} />
        <Kpi label="Scenāriji" value={fmtPct(avg(group.map(runAvg).filter((p): p is number => p !== null)))} note={`izgājuši ${group.filter((l) => l.runs.length).length} no ${group.length}`} />
        <Kpi label="Jautājumi AI palīgam" value={group.reduce((a, l) => a + l.asks.length, 0)} note={`${topAsked.filter((a) => !a.answered).length} bez atbildes avotos`} />
      </div>

      <div className="row-between" style={{ marginBottom: "0.6rem" }}>
        <h2>Zemessargi · {group.length}</h2>
        <span className="small muted">Augšā tie, kam vajag palīdzību</span>
      </div>
      <div className="table-wrap panel-table" style={{ marginBottom: "2rem" }}>
        <table>
          <thead>
            <tr>
              <th>Kods</th>
              <th>Vienība</th>
              <th>Viela</th>
              {course.map((m) => (
                <th key={m.n}>{m.n}. mod. tests</th>
              ))}
              <th>Scenāriji</th>
              <th>AI jaut.</th>
              <th>Aktīvs</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((l) => (
              <tr key={l.id} className={`row-link${needsReview(l) ? " row-flag" : ""}`} tabIndex={0} onClick={() => openPerson(l.id)} onKeyDown={(e) => e.key === "Enter" && openPerson(l.id)}>
                <td className="mono">
                  {l.id}
                  {l.live && <span className="badge badge-ok">tava ierīce</span>}
                </td>
                <td className="muted">{l.squad}</td>
                <td>
                  <span className="cellbar">
                    <span className="bar">
                      <span style={{ width: `${readPct(l)}%` }} />
                    </span>
                    {readPct(l)}%
                  </span>
                </td>
                {course.map((m) => (
                  <td key={m.n} className="mono" style={{ color: pctColor(l.tests[m.n]?.pct) }}>
                    {l.tests[m.n] ? `${l.tests[m.n].pct}%` : "—"}
                  </td>
                ))}
                <td className="mono" style={{ color: pctColor(runAvg(l)) }}>
                  {l.runs.length ? `${runAvg(l)}% · ${l.runs.length}` : "—"}
                </td>
                <td className="mono">{l.asks.length || "—"}</td>
                <td className="muted">{ago(l.lastActive)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {group.length === 0 && <p className="small muted" style={{ padding: "1rem" }}>Neviens zemessargs neatbilst filtriem.</p>}
      </div>

      <div className="grid-2">
        <section className="panel-box">
          <h2>Biežākās kļūdas testos</h2>
          <ol className="plain-list">
            {topMisses.map((m) => (
              <li key={m.q}>
                <span className="grow">
                  {m.q}
                  <small>Nodarbība {m.lesson}</small>
                </span>
                <span className="mono" style={{ color: "var(--flag)" }}>
                  {Math.round((m.wrong / m.total) * 100)}%
                </span>
              </li>
            ))}
          </ol>
          <p className="tiny faint">Daļa no atbildēm, kas bija nepareizas. Tēmas virs 30% vērts pārrunāt nodarbībā.</p>
        </section>
        <section className="panel-box">
          <h2>Ko jautā AI palīgam</h2>
          <ol className="plain-list">
            {topAsked.map((a) => (
              <li key={a.q}>
                <span className="grow">
                  {a.q}
                  <small style={{ color: a.answered ? "var(--accent)" : "var(--flag)" }}>{a.answered ? "Atbildēts no avota" : "Avotos nav · vajag instruktora atbildi"}</small>
                </span>
                <span className="mono">{a.n}×</span>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </>
  );
}

function LearnerDetail({ l, onBack }: { l: LearnerView; onBack: () => void }) {
  const { course } = useCourse();
  return (
    <>
      <button type="button" className="small" style={{ color: "var(--accent)", marginBottom: "0.75rem" }} onClick={onBack}>
        ← Visi zemessargi
      </button>
      <DeskHead title={l.id} sub={`${l.squad} · pēdējā aktivitāte ${ago(l.lastActive)}${l.live ? " · dati no šīs ierīces" : ""}`} />

      <div className="grid-2" style={{ alignItems: "start" }}>
        <section className="panel-box">
          <h2>Mācības</h2>
          {course.map((m) => {
            const read = m.lessons.filter((x) => l.read.includes(x.id)).length;
            return (
              <div key={m.n} className="stack" style={{ gap: "0.3rem" }}>
                <div className="row-between small">
                  <span>
                    {m.n}. modulis · {m.title}
                  </span>
                  <span className="muted">
                    {read}/{m.lessons.length}
                  </span>
                </div>
                <span className="bar">
                  <span style={{ width: `${(read / m.lessons.length) * 100}%` }} />
                </span>
              </div>
            );
          })}
        </section>

        <section className="panel-box">
          <h2>Jautājumi AI palīgam</h2>
          {l.asks.length === 0 ? (
            <p className="small muted">Nav jautājumu.</p>
          ) : (
            <ol className="plain-list">
              {l.asks.map((a, i) => (
                <li key={i}>
                  <span className="grow">
                    {a.q}
                    <small style={{ color: a.answered ? "var(--accent)" : "var(--flag)" }}>{a.answered ? "Atbildēts no avota" : "Avotos nav"}</small>
                  </span>
                  <span className="tiny faint">{a.date.split("-").reverse().join(".")}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>

      <h2 style={{ margin: "1.5rem 0 0.6rem" }}>Moduļu testi</h2>
      <div className="stack">
        {course.map((m) => {
          const t = l.tests[m.n];
          const wrong = (t?.answers ?? []).filter((a) => !a.ok);
          return (
            <details key={m.n} className="log" open={wrong.length > 0}>
              <summary>
                <span className="grow">
                  {m.n}. modulis · {m.title}
                </span>
                <span style={{ color: pctColor(t?.pct) }}>{t ? `${t.pct}% · ${wrong.length} kļūdas` : "nav kārtots"}</span>
              </summary>
              {t && (
                <ol className="answers">
                  {wrong.length === 0 && <li className="ok">Visas atbildes pareizas.</li>}
                  {wrong.map((a, i) => (
                    <li key={i} className="miss">
                      <p>{a.q}</p>
                      <p className="small">
                        Atbildēja: <b>{a.chosen}</b> · Pareizi: <b>{a.right}</b> · Nodarbība {a.lesson}
                      </p>
                    </li>
                  ))}
                </ol>
              )}
            </details>
          );
        })}
      </div>

      <h2 style={{ margin: "1.5rem 0 0.6rem" }}>Scenāriji</h2>
      {l.runs.length === 0 ? (
        <p className="small muted">Neviens scenārijs nav iziets.</p>
      ) : (
        <div className="stack">
          {l.runs.map((r, i) => (
            <details key={i} className="log">
              <summary>
                <span className="grow">
                  {SCENARIOS.find((s) => s.id === r.scenario)?.title} · {r.date.split("-").reverse().join(".")}
                </span>
                <span style={{ color: pctColor(r.pct) }}>{r.pct}%</span>
              </summary>
              <ol className="answers">
                {r.steps ? (
                  r.steps.map((s, k) => (
                    <li key={k} className={s.pct >= PASS ? "ok" : "miss"}>
                      <p>{s.q}</p>
                      <p className="small">
                        Atbilde: <b>{s.answer}</b> · {s.pct}%
                      </p>
                      {s.note && <p className="small">{s.note}</p>}
                    </li>
                  ))
                ) : (
                  <li className={r.missed.length ? "miss" : "ok"}>{r.missed.length ? `Izlaistās tēmas: nodarbības ${r.missed.join(", ")}` : "Visi kritēriji izpildīti."}</li>
                )}
              </ol>
            </details>
          ))}
        </div>
      )}
    </>
  );
}
