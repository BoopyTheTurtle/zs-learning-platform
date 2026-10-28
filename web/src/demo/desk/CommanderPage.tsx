import { useState } from "react";
import { logAccess } from "../api";
import { COMPLETION_TREND, MEMBERS, SQUADS } from "../data/seed";
import type { Readiness } from "../data/seed";
import { DemoBadge, DraftBadge, Icon, LineChart, SimBadge } from "../ui";
import { DeskHead, DeskShell, Kpi } from "./DeskShell";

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
        { id: "parskats", label: "Gatavības pārskats", icon: "shield" },
        { id: "personas", label: "Personu statuss", icon: "users" },
      ]}
    >
      {tab === "parskats" ? <Overview onPeople={() => setTab("personas")} /> : <People />}
    </DeskShell>
  );
}

function Overview({ onPeople }: { onPeople: () => void }) {
  const members = SQUADS.reduce((a, s) => a + s.members, 0);
  const meeting = SQUADS.reduce((a, s) => a + s.meeting, 0);
  const refresher = SQUADS.reduce((a, s) => a + s.refresher, 0);
  const notAssessed = SQUADS.reduce((a, s) => a + s.notAssessed, 0);
  const overdue = MEMBERS.reduce((a, m) => a + m.overdue, 0) + 6;
  const pct = Math.round((meeting / members) * 100);

  return (
    <>
      <DeskHead
        title="1. kājnieku rota (demo): TCCC/CLS gatavība"
        sub="Gatavība nozīmē atbilstību instruktora apstiprinātiem kritērijiem digitālajās zināšanu pārbaudēs. Tā nepierāda praktiskās prasmes."
        right={
          <div className="row wrap">
            <DemoBadge />
            <DraftBadge>Kritēriji: melnraksts</DraftBadge>
          </div>
        }
      />
      <div className="kpis" style={{ marginBottom: "1rem" }}>
        <Kpi label="Atbilst kritērijiem" value={`${pct}%`} note={`${meeting} no ${members} zemessargiem`} tone="ok" />
        <Kpi label="Jāatkārto" value={refresher} note="ieteicams atkārtošanas treniņš" />
        <Kpi label="Nav novērtēts" value={notAssessed} note="nav veikta sākuma pārbaude" />
        <Kpi label="Kavēti uzdevumi" value={overdue} note="termiņš pagājis" tone="crit" />
      </div>

      <div className="grid-2">
        <section className="card stack">
          <div className="row-between">
            <h2>Atbilstība kritērijiem pa nedēļām</h2>
            <span className="small muted">12 ned.</span>
          </div>
          <LineChart points={COMPLETION_TREND} labels={COMPLETION_TREND.map((_, i) => (i === 11 ? "šī ned." : i % 3 === 0 ? `−${11 - i} ned.` : ""))} height={200} min={0} max={100} />
          <span className="tiny faint">Rotas zemessargu daļa, kas atbilst kritērijiem.</span>
        </section>

        <section className="card stack">
          <h2>Apakšvienības</h2>
          {SQUADS.map((s) => (
            <div key={s.id} className="stack" style={{ gap: "0.35rem" }}>
              <div className="row-between small">
                <strong>{s.label}</strong>
                <span className="muted">
                  {Math.round((s.meeting / s.members) * 100)}% · {s.members} pers.
                </span>
              </div>
              <div style={{ display: "flex", height: 12, borderRadius: 6, overflow: "hidden", background: "var(--surface-3)" }} role="img" aria-label={`${s.label}: gatavi ${s.meeting}, jāatkārto ${s.refresher}, nav novērtēti ${s.notAssessed}`}>
                <span style={{ width: `${(s.meeting / s.members) * 100}%`, background: "var(--olive-muted)" }} />
                <span style={{ width: `${(s.refresher / s.members) * 100}%`, background: "var(--sand)" }} />
                <span style={{ width: `${(s.notAssessed / s.members) * 100}%`, background: "#5b6157" }} />
              </div>
            </div>
          ))}
          <div className="row wrap tiny muted" style={{ gap: "1rem" }}>
            <span className="row" style={{ gap: 6 }}>
              <i className="dot" style={{ background: "var(--olive-muted)" }} /> Gatavs
            </span>
            <span className="row" style={{ gap: 6 }}>
              <i className="dot" style={{ background: "var(--sand)" }} /> Jāatkārto
            </span>
            <span className="row" style={{ gap: 6 }}>
              <i className="dot" style={{ background: "#5b6157" }} /> Nav novērtēts
            </span>
          </div>
        </section>
      </div>

      <section className="card row-between wrap" style={{ marginTop: "1rem" }}>
        <div className="stack" style={{ gap: "0.25rem" }}>
          <strong>{refresher + notAssessed} zemessargiem ieteicams atkārtošanas treniņš</strong>
          <span className="small muted">Personu saraksts pieejams pēc lomas. Atvēršana tiek reģistrēta audita žurnālā.</span>
        </div>
        <button type="button" className="btn btn-secondary" onClick={onPeople}>
          <Icon name="lock" size={18} /> Personu statuss
        </button>
      </section>

      <p className="tiny faint" style={{ marginTop: "1rem" }}>
        Mācību dati kalpo tikai mācību plānošanai. Tos neizmanto disciplinārām vai citām nelabvēlīgām darbībām.
      </p>
    </>
  );
}

function People() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <DeskHead
        title="Personu statuss"
        sub="Tikai pseidonīmi un gatavības statuss. Bez rezultātiem, atbildēm vai medicīniskas informācijas."
        right={<SimBadge>Lomu pārbaude: simulēta</SimBadge>}
      />
      {!open ? (
        <section className="card stack" style={{ maxWidth: 560 }}>
          <span style={{ color: "var(--sand)" }}>
            <Icon name="lock" size={28} />
          </span>
          <h2>Ierobežotas pieejamības informācija</h2>
          <p className="small muted">
            Personu līmeņa statuss pieejams komandierim tikai savas vienības ietvaros. Skatījums tiks reģistrēts audita žurnālā ar tavu ID un laiku.
          </p>
          <button
            type="button"
            className="btn btn-primary"
            style={{ justifySelf: "start" }}
            onClick={() => {
              logAccess(COMMANDER, "1. kājnieku rota (demo)");
              setOpen(true);
            }}
          >
            Atvērt un reģistrēt piekļuvi
          </button>
        </section>
      ) : (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Pseidonīms</th>
                <th>Apakšvienība</th>
                <th>Statuss</th>
                <th>Pēdējā aktivitāte</th>
                <th>Kavēti uzdevumi</th>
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
            Rādīti tikai zemessargi, kuriem ieteicams treniņš. Vārdus sasaista ar pseidonīmiem tikai vienības personāla sistēmā.
          </p>
        </div>
      )}
    </>
  );
}
