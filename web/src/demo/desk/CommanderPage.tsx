import { useState } from "react";
import { logAccess } from "../api";
import { COMPLETION_TREND, MEMBERS, SQUADS } from "../data/seed";
import type { Readiness } from "../data/seed";
import { useCourse } from "../courseStore";
import { groupLearners } from "../data/group";
import { useLearn } from "../learn";
import { DemoBadge, Icon, LineChart, SimBadge } from "../ui";
import { DeskHead, DeskShell } from "./DeskShell";

const STATUS_CLS: Record<Readiness, string> = { Gatavs: "badge-ok", Jāatkārto: "badge-warn", "Nav novērtēts": "badge-neutral" };
const COMMANDER = "kmd-02";

/**
 * Commander view: unit readiness for planning refresher training. Shows status against the
 * approved criteria only, never scores, answers, or medical information (ADR-0012).
 */
export default function CommanderPage() {
  const [tab, setTab] = useState("parskats");
  return (
    <DeskShell
      role="Komandieris"
      who={`${COMMANDER} · 1. kājnieku rota (demo)`}
      active={tab}
      onNav={setTab}
      nav={[
        { id: "parskats", label: "Rotas gatavība", icon: "shield" },
        { id: "personas", label: "Kam jāatkārto", icon: "users" },
      ]}
    >
      {tab === "parskats" ? <Overview onPeople={() => setTab("personas")} /> : <People />}
    </DeskShell>
  );
}

const COLORS = { ready: "var(--accent)", refresh: "var(--flag)", none: "var(--surface-3)" };

function Split({ ready, refresh, none, total }: { ready: number; refresh: number; none: number; total: number }) {
  return (
    <span className="split" role="img" aria-label={`Gatavi ${ready}, jāatkārto ${refresh}, nav sākuši ${none}`}>
      <span style={{ width: `${(ready / total) * 100}%`, background: COLORS.ready }} />
      <span style={{ width: `${(refresh / total) * 100}%`, background: COLORS.refresh }} />
      <span style={{ width: `${(none / total) * 100}%`, background: COLORS.none }} />
    </span>
  );
}

/** Plain-language readiness: how many are ready, where the gaps are, and what to do next. */
function Overview({ onPeople }: { onPeople: () => void }) {
  const { course } = useCourse();
  const live = useLearn();
  const total = SQUADS.reduce((a, s) => a + s.members, 0);
  const ready = SQUADS.reduce((a, s) => a + s.meeting, 0);
  const refresh = SQUADS.reduce((a, s) => a + s.refresher, 0);
  const none = SQUADS.reduce((a, s) => a + s.notAssessed, 0);
  const pct = Math.round((ready / total) * 100);
  const weakest = [...SQUADS].sort((a, b) => a.meeting / a.members - b.meeting / b.members)[0];

  // Topic-level only: which lessons the unit gets wrong most, never who.
  const byLesson = new Map<string, number>();
  for (const l of groupLearners(course, live))
    for (const t of Object.values(l.tests)) for (const a of t.answers ?? []) if (!a.ok) byLesson.set(a.lesson, (byLesson.get(a.lesson) ?? 0) + 1);
  const topLesson = [...byLesson.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
  const topTitle = course.flatMap((m) => m.lessons).find((l) => l.id === topLesson)?.title;

  return (
    <>
      <DeskHead title="Rotas gatavība" sub="Cik zemessargu ir apguvuši TCCC pamatus un nokārtojuši moduļu testus. Atsevišķu cilvēku atbildes šeit neredz." right={<DemoBadge />} />

      <section className="panel-box" style={{ marginBottom: "1.25rem" }}>
        <span className="eyebrow">1. kājnieku rota (demo)</span>
        <p className="headline">
          <b style={{ color: COLORS.ready }}>{pct}%</b> gatavi · {ready} no {total} zemessargiem
        </p>
        <Split ready={ready} refresh={refresh} none={none} total={total} />
        <div className="legend">
          <span>
            <i style={{ background: COLORS.ready }} /> Gatavi {ready}
          </span>
          <span>
            <i style={{ background: COLORS.refresh }} /> Jāatkārto {refresh}
          </span>
          <span>
            <i style={{ background: COLORS.none }} /> Nav sākuši {none}
          </span>
        </div>
      </section>

      <div className="grid-2" style={{ alignItems: "start" }}>
        <section className="panel-box">
          <h2>Pa vadiem</h2>
          {SQUADS.map((s) => (
            <div key={s.id} className="stack" style={{ gap: "0.35rem" }}>
              <div className="row-between">
                <span>{s.label}</span>
                <span className="small">
                  <b className="mono" style={{ fontWeight: 500 }}>{Math.round((s.meeting / s.members) * 100)}%</b> · {s.meeting} no {s.members}
                </span>
              </div>
              <Split ready={s.meeting} refresh={s.refresher} none={s.notAssessed} total={s.members} />
              <span className="tiny faint">
                {s.refresher} jāatkārto · {s.notAssessed} nav sākuši
              </span>
            </div>
          ))}
        </section>

        <section className="panel-box">
          <h2>Ko ieteicams darīt</h2>
          <ol className="todo">
            <li>
              Ieplānot atkārtošanas nodarbību <b>{weakest.label.replace(/vads$/, "vadam").replace(/nodaļa$/, "nodaļai")}</b>: gatavi tikai {Math.round((weakest.meeting / weakest.members) * 100)}%.
            </li>
            {topTitle && (
              <li>
                Nodarbībā pārrunāt tēmu <b>{topTitle}</b>: tajā rotā visbiežāk kļūdās.
              </li>
            )}
            <li>
              Atgādināt <b>{none}</b> zemessargiem sākt mācības lietotnē.
            </li>
          </ol>
          <button type="button" className="btn btn-secondary" style={{ justifySelf: "start" }} onClick={onPeople}>
            <Icon name="lock" size={16} /> Kam jāatkārto (personu saraksts)
          </button>
        </section>
      </div>

      <section className="panel-box" style={{ marginTop: "1.25rem" }}>
        <div className="row-between">
          <h2>Kā mainās gatavība</h2>
          <span className="small muted">
            12 nedēļās: {COMPLETION_TREND[0]}% → {COMPLETION_TREND[COMPLETION_TREND.length - 1]}%
          </span>
        </div>
        <LineChart points={COMPLETION_TREND} labels={COMPLETION_TREND.map((_, i) => (i === 11 ? "šonedēļ" : i % 3 === 0 ? `pirms ${11 - i} ned.` : ""))} height={180} min={0} max={100} />
      </section>

      <p className="tiny faint" style={{ marginTop: "1rem" }}>
        Dati paredzēti tikai mācību plānošanai, ne disciplinārām darbībām. Gatavība nozīmē nokārtotus testus lietotnē, ne pārbaudītas praktiskās prasmes.
      </p>
    </>
  );
}

function People() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <DeskHead
        title="Kam jāatkārto"
        sub="Tikai kodi un statuss. Rezultātus, atbildes un veselības informāciju komandieris neredz."
        right={<SimBadge>Lomu pārbaude: simulēta</SimBadge>}
      />
      {!open ? (
        <section className="card stack" style={{ maxWidth: 560 }}>
          <span style={{ color: "var(--sand)" }}>
            <Icon name="lock" size={28} />
          </span>
          <h2>Saraksts ar personām</h2>
          <p className="small muted">Redzi tikai savas vienības zemessargus. Katru atvēršanu pieraksta audita žurnālā.</p>
          <button
            type="button"
            className="btn btn-primary"
            style={{ justifySelf: "start" }}
            onClick={() => {
              logAccess(COMMANDER, "1. kājnieku rota (demo)");
              setOpen(true);
            }}
          >
            Atvērt sarakstu
          </button>
        </section>
      ) : (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Kods</th>
                <th>Vads</th>
                <th>Statuss</th>
                <th>Pēdējā aktivitāte</th>
                <th>Nokavēti uzdevumi</th>
              </tr>
            </thead>
            <tbody>
              {MEMBERS.map((m) => (
                <tr key={m.id}>
                  <td>
                    <strong>{m.id}</strong>
                  </td>
                  <td>{m.squad}</td>
                  <td>
                    <span className={`badge ${STATUS_CLS[m.status]}`}>{m.status}</span>
                  </td>
                  <td className="muted">pirms {m.lastActivity} d.</td>
                  <td>{m.overdue ? <span className="badge badge-crit">{m.overdue}</span> : <span className="muted">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="tiny faint" style={{ marginTop: "0.75rem" }}>
            Rādīti tikai tie, kam ieteicams atkārtot. Kodu ar vārdu sasaista tikai vienības personāla sistēmā.
          </p>
        </div>
      )}
    </>
  );
}
