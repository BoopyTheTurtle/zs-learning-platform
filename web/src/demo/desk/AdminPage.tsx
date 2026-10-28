import { useState } from "react";
import { ADMIN_ID, approveRequest, denyRequest, extend, grantState, LEVELS, revoke, useAccess, type GrantState, type Level } from "../accessStore";
import { DeskHead, DeskShell, Kpi } from "./DeskShell";

const fmt = (d: string) => d.split("-").reverse().join(".");
const STATE_CLS: Record<GrantState, string> = { Aktīva: "badge-ok", "Beidzas drīz": "badge-warn", Beigusies: "badge-neutral", Atsaukta: "badge-crit" };

/**
 * Administrator: grants, extends and revokes access to data, approves requests, and reads the
 * access log. Sees who can see what, never the learners' answers (separation of duties).
 */
export default function AdminPage() {
  const access = useAccess();
  const [tab, setTab] = useState("pieklves");
  return (
    <DeskShell
      role="Administrators"
      me={{ id: ADMIN_ID, role: "Administrators" }}
      active={tab}
      onNav={setTab}
      nav={[
        { id: "pieklves", label: "Piekļuves", icon: "lock" },
        { id: "pieprasijumi", label: "Pieprasījumi", icon: "inbox", count: access.requests.length },
        { id: "limeni", label: "Datu līmeņi", icon: "layers" },
        { id: "vesture", label: "Darbību vēsture", icon: "list" },
      ]}
    >
      {tab === "pieklves" && <Grants />}
      {tab === "pieprasijumi" && <Requests />}
      {tab === "limeni" && <Levels />}
      {tab === "vesture" && <Log />}
    </DeskShell>
  );
}

function Grants() {
  const { grants, requests } = useAccess();
  const [filter, setFilter] = useState<GrantState | "">("");
  const states: GrantState[] = ["Aktīva", "Beidzas drīz", "Beigusies", "Atsaukta"];
  const order: Record<GrantState, number> = { "Beidzas drīz": 0, Aktīva: 1, Beigusies: 2, Atsaukta: 3 };
  const rows = grants.filter((g) => !filter || grantState(g) === filter).sort((a, b) => order[grantState(a)] - order[grantState(b)] || a.to.localeCompare(b.to));
  const n = (s: GrantState) => grants.filter((g) => grantState(g) === s).length;

  return (
    <>
      <DeskHead title="Piekļuves" sub="Kam, kādiem datiem un līdz kuram datumam ir piekļuve. Piekļuve vienmēr ir uz laiku un beidzas pati." />
      <div className="kpis" style={{ marginBottom: "1.5rem" }}>
        <Kpi label="Aktīvas" value={n("Aktīva") + n("Beidzas drīz")} note="piekļuves šobrīd" tone="ok" />
        <Kpi label="Beidzas 7 dienās" value={n("Beidzas drīz")} note="jālemj: pagarināt vai ļaut beigties" />
        <Kpi label="Pieprasījumi" value={requests.length} note="gaida lēmumu" />
        <Kpi label="Atsauktas" value={n("Atsaukta")} note="pēdējā laikā" />
      </div>
      <div className="filters">
        <div className="chips" role="group" aria-label="Statuss">
          <button type="button" className={!filter ? "on" : ""} onClick={() => setFilter("")}>
            Visas <span className="mono">{grants.length}</span>
          </button>
          {states.map((s) => (
            <button key={s} type="button" className={filter === s ? "on" : ""} onClick={() => setFilter(filter === s ? "" : s)} disabled={!n(s)}>
              {s} <span className="mono">{n(s)}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="table-wrap panel-table">
        <table>
          <thead>
            <tr>
              <th>Kods</th>
              <th>Loma</th>
              <th>Vienība</th>
              <th>Līmenis</th>
              <th>No – līdz</th>
              <th>Statuss</th>
              <th>Darbības</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((g) => {
              const st = grantState(g);
              return (
                <tr key={g.id} className={st === "Beidzas drīz" ? "row-flag" : ""}>
                  <td className="mono">{g.who}</td>
                  <td>{g.role}</td>
                  <td className="muted">{g.scope}</td>
                  <td title={LEVELS[g.level].sees}>
                    <span className="mono">{LEVELS[g.level].short}</span> {LEVELS[g.level].name}
                  </td>
                  <td className="mono muted">
                    {fmt(g.from)} – {fmt(g.to)}
                  </td>
                  <td>
                    <span className={`badge ${STATE_CLS[st]}`}>{st}</span>
                  </td>
                  <td>
                    <span className="row" style={{ gap: "0.75rem" }}>
                      {g.who !== ADMIN_ID && (
                        <button type="button" className="small" style={{ color: "var(--accent)" }} onClick={() => extend(g.id, 30)}>
                          +30 d.
                        </button>
                      )}
                      {g.who !== ADMIN_ID && (st === "Aktīva" || st === "Beidzas drīz") && (
                        <button type="button" className="small link-danger" onClick={() => revoke(g.id)}>
                          Atsaukt
                        </button>
                      )}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="tiny faint" style={{ marginTop: "0.75rem" }}>
        Administrators savu piekļuvi nevar mainīt pats; to dara drošības dienests. Katra darbība nonāk darbību vēsturē.
      </p>
    </>
  );
}

function Requests() {
  const { requests } = useAccess();
  const [days, setDays] = useState(90);
  return (
    <>
      <DeskHead title="Pieprasījumi" sub="Instruktori un komandieri pieprasa piekļuvi no sava profila. Apstiprinot piekļuve tiek dota uz noteiktu laiku." />
      {requests.length === 0 ? (
        <p className="small muted">Nav pieprasījumu.</p>
      ) : (
        <>
          <div className="filters">
            <label className="row small" style={{ gap: "0.5rem" }}>
              Piešķirt uz
              <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
                <option value={30}>30 dienām</option>
                <option value={90}>90 dienām</option>
                <option value={180}>180 dienām</option>
              </select>
            </label>
          </div>
          <div className="stack">
            {requests.map((r) => (
              <section key={r.id} className="panel-box">
                <div className="row-between wrap">
                  <span>
                    <span className="mono">{r.who}</span> · {r.role} · {r.scope}
                  </span>
                  <span className="tiny faint">{fmt(r.date)}</span>
                </div>
                <p className="small">
                  Prasa: <b style={{ fontWeight: 500 }}>{LEVELS[r.level].short} {LEVELS[r.level].name}</b> — {LEVELS[r.level].sees.toLowerCase()}
                </p>
                <p className="small muted">Iemesls: {r.reason}</p>
                <div className="row">
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => approveRequest(r.id, days)}>
                    Apstiprināt uz {days} d.
                  </button>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => denyRequest(r.id)}>
                    Noraidīt
                  </button>
                </div>
              </section>
            ))}
          </div>
        </>
      )}
    </>
  );
}

const DATA: { what: string; levels: Partial<Record<Level | 0, string>> }[] = [
  { what: "Kopējā gatavība un skaitļi", levels: { 0: "savi", 1: "jā", 2: "jā", 3: "jā" } },
  { what: "Statuss pa kodiem (gatavs / jāatkārto)", levels: { 0: "savs", 2: "sava vienība", 3: "sava grupa" } },
  { what: "Testu atbildes un kļūdas", levels: { 0: "savas", 3: "sava grupa" } },
  { what: "Scenāriju atbildes", levels: { 0: "savas", 3: "sava grupa" } },
  { what: "Jautājumi AI palīgam", levels: { 0: "savi", 3: "sava grupa" } },
  { what: "Mācību satura labošana", levels: { 3: "melnraksts + apstiprināšana" } },
  { what: "Piekļuvju piešķiršana un atsaukšana", levels: { 4: "jā" } },
  { what: "Darbību vēsture", levels: { 4: "jā" } },
];

function Levels() {
  const cols: { key: Level | 0; label: string }[] = [
    { key: 0, label: "Zemessargs" },
    { key: 1, label: "L1 Kopsavilkums" },
    { key: 2, label: "L2 Statuss" },
    { key: 3, label: "L3 Atbildes" },
    { key: 4, label: "L4 Piekļuves" },
  ];
  return (
    <>
      <DeskHead title="Datu līmeņi" sub="Ko redz katrs līmenis. Piekļuvi dod tikai tik, cik vajag darbam, un tikai savai vienībai." />
      <div className="table-wrap panel-table" style={{ marginBottom: "1.5rem" }}>
        <table className="matrix">
          <thead>
            <tr>
              <th>Dati</th>
              {cols.map((c) => (
                <th key={c.key}>{c.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {DATA.map((d) => (
              <tr key={d.what}>
                <td>{d.what}</td>
                {cols.map((c) => (
                  <td key={c.key} className={d.levels[c.key] ? "yes" : "no"}>
                    {d.levels[c.key] ?? "—"}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <section className="panel-box">
        <h2>Datu drošības principi</h2>
        <ol className="plain-list">
          <li>
            <span className="grow">
              Tikai pseidonīmi
              <small>Kodu ar vārdu sasaista vienības personāla sistēma. Šajā platformā vārdu nav.</small>
            </span>
          </li>
          <li>
            <span className="grow">
              Piekļuve uz laiku
              <small>Katrai piekļuvei ir beigu datums. Pēc tā tā beidzas pati, bez darbības.</small>
            </span>
          </li>
          <li>
            <span className="grow">
              Mazākās nepieciešamās tiesības
              <small>Komandieris redz statusu, ne atbildes. Administrators pārvalda piekļuves, bet neredz mācību datus.</small>
            </span>
          </li>
          <li>
            <span className="grow">
              Viss tiek pierakstīts
              <small>Piešķiršana, atsaukšana un katra personu datu atvēršana nonāk darbību vēsturē, ko nevar labot.</small>
            </span>
          </li>
          <li>
            <span className="grow">
              Tikai mācību plānošanai
              <small>Datus neizmanto disciplinārām vai citām nelabvēlīgām darbībām.</small>
            </span>
          </li>
        </ol>
      </section>
    </>
  );
}

function Log() {
  const { log } = useAccess();
  const [actor, setActor] = useState("");
  const actors = [...new Set(log.map((e) => e.actor))];
  const rows = log.filter((e) => !actor || e.actor === actor);
  return (
    <>
      <DeskHead title="Darbību vēsture" sub="Piekļuvju izmaiņas un personu datu atvēršana. Ierakstus nevar labot vai dzēst." />
      <div className="filters">
        <select value={actor} onChange={(e) => setActor(e.target.value)} aria-label="Kas">
          <option value="">Visi</option>
          {actors.map((a) => (
            <option key={a}>{a}</option>
          ))}
        </select>
      </div>
      <div className="table-wrap panel-table">
        <table>
          <thead>
            <tr>
              <th>Datums</th>
              <th>Kas</th>
              <th>Darbība</th>
              <th>Kam / ko</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.id}>
                <td className="mono muted">{fmt(e.date)}</td>
                <td className="mono">{e.actor}</td>
                <td>{e.action}</td>
                <td className="muted">{e.target}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
