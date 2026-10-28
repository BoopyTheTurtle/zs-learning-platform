import { useState } from "react";
import { approveProposal, publishProposal, rejectProposal, requestChanges, topicOf, useDb } from "../api";
import { MODULES, SCENARIO, refLabel } from "../data/content";
import { ENGAGEMENT, TOPIC_ERRORS } from "../data/seed";
import type { Proposal, ProposalStatus } from "../data/types";
import { DemoBadge, DraftBadge, Icon, Meter, SimBadge } from "../ui";
import { DeskHead, DeskShell, Kpi, fmtDate } from "./DeskShell";

export const STATUS: Record<ProposalStatus, { label: string; cls: string }> = {
  draft: { label: "Gaida pārskatīšanu", cls: "badge-draft" },
  changes_requested: { label: "Pieprasītas izmaiņas", cls: "badge-warn" },
  approved: { label: "Apstiprināts", cls: "badge-ok" },
  rejected: { label: "Noraidīts", cls: "badge-crit" },
  published: { label: "Publicēts", cls: "badge-ok" },
};

/** Instructor dashboard: the human gate for every AI draft (PRN-07, AUT-07). */
export default function InstructorPage() {
  const db = useDb();
  const [tab, setTab] = useState("rinda");
  const waiting = db.proposals.filter((p) => p.status === "draft").length;

  return (
    <DeskShell
      role="Instruktors"
      who="instr-07 · 1. kājnieku rota (demo)"
      active={tab}
      onNav={setTab}
      nav={[
        { id: "rinda", label: "Pārskatīšanas rinda", icon: "inbox", count: waiting },
        { id: "saturs", label: "Mācību saturs", icon: "layers" },
        { id: "analitika", label: "Kļūdas un iesaiste", icon: "chart" },
        { id: "audits", label: "Audita žurnāls", icon: "list" },
      ]}
    >
      {tab === "rinda" && <Queue proposals={db.proposals} />}
      {tab === "saturs" && <Content />}
      {tab === "analitika" && <Analytics />}
      {tab === "audits" && <Audit />}
    </DeskShell>
  );
}

function Queue({ proposals }: { proposals: Proposal[] }) {
  const [filter, setFilter] = useState<"open" | "all">("open");
  const list = proposals.filter((p) => filter === "all" || p.status === "draft" || p.status === "changes_requested" || p.status === "approved");
  const [selected, setSelected] = useState<string>(list[0]?.id ?? "");
  const current = proposals.find((p) => p.id === selected) ?? list[0];

  return (
    <>
      <DeskHead
        title="Pārskatīšanas rinda"
        sub="AI sagatavo tikai melnrakstus. Publicēt var tikai pārskatītu un apstiprinātu materiālu, un katra darbība nonāk audita žurnālā."
        right={
          <div className="seg" role="group" aria-label="Filtrs">
            <button type="button" className={filter === "open" ? "on" : ""} onClick={() => setFilter("open")}>
              Atvērtie
            </button>
            <button type="button" className={filter === "all" ? "on" : ""} onClick={() => setFilter("all")}>
              Visi
            </button>
          </div>
        }
      />
      <div className="table-wrap" style={{ marginBottom: "1.75rem" }}>
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Nosaukums</th>
              <th>Veids</th>
              <th>Tēma</th>
              <th>Versija</th>
              <th>Izveidots</th>
              <th>Statuss</th>
            </tr>
          </thead>
          <tbody>
            {list.map((p) => (
              <tr
                key={p.id}
                className={`row-link${current?.id === p.id ? " row-on" : ""}`}
                onClick={() => setSelected(p.id)}
                tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && setSelected(p.id)}
                aria-selected={current?.id === p.id}
              >
                <td className="mono">{p.id}</td>
                <td>{p.title}</td>
                <td className="muted">{p.kind === "learner_question" ? "Kursanta jautājums" : "AI scenārija stāsts"}</td>
                <td className="muted">{topicOf(p.topic).title}</td>
                <td className="mono">v{p.version}</td>
                <td className="mono muted">{fmtDate(p.createdAt)}</td>
                <td>
                  <span className={`badge ${STATUS[p.status].cls}`}>{STATUS[p.status].label}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {list.length === 0 && <p className="muted" style={{ padding: "1rem 0" }}>Rinda ir tukša.</p>}
      </div>
      <div>
        {current && <Review key={current.id} p={current} />}
      </div>
    </>
  );
}

function Review({ p }: { p: Proposal }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const decisions = SCENARIO.decisions.filter((d) => p.decisionIds.includes(d.id));
  const open = p.status === "draft" || p.status === "changes_requested";

  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setNote("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Kļūda");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack-lg" aria-label={`Priekšlikums ${p.id}`}>
      <div className="row-between wrap">
        <div className="stack" style={{ gap: "0.25rem" }}>
          <span className="tiny faint">
            {p.id} · versija {p.version} · izveidoja {p.createdBy}
          </span>
          <h2>{p.title}</h2>
        </div>
        <div className="row wrap">
          {p.kind === "scenario_story" && <span className="badge badge-sim">AI melnraksts</span>}
          <span className={`badge ${STATUS[p.status].cls}`}>{STATUS[p.status].label}</span>
        </div>
      </div>

      <div className="grid-2">
        <div className="stack">
          <span className="eyebrow">{p.kind === "learner_question" ? "Kursanta jautājums" : "AI melnraksts: tikai situācijas stāsts"}</span>
          <div className="card" style={{ background: "var(--surface-2)" }}>
            {p.draft}
          </div>
          {p.kind === "learner_question" && (
            <p className="small muted">AI avotos atbildi neatrada un neatbildēja. Atbildi sagatavo instruktors un pievieno apstiprinātajam saturam.</p>
          )}
          <span className="eyebrow">Validatora pārbaudes</span>
          <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: "0.35rem" }}>
            {p.checks.map((c) => (
              <li key={c.label} className="row small">
                <span style={{ color: c.ok ? "var(--olive-light)" : "var(--amber)" }}>
                  <Icon name={c.ok ? "check" : "info"} size={18} />
                </span>
                {c.label}
              </li>
            ))}
          </ul>
        </div>

        <div className="stack">
          <span className="eyebrow">Oriģinālais avots un lēmumi</span>
          {decisions.length === 0 && p.refs.length === 0 && <div className="placeholder small">Avots nav piesaistīts.</div>}
          {decisions.map((d) => {
            const key = d.options.find((o) => o.id === d.sourceKey);
            return (
              <div key={d.id} className="source">
                <span className="small">
                  <strong>{d.question}</strong> → {key?.text}
                </span>
                <blockquote className="small">«{d.quote}»</blockquote>
                <span className="tiny muted">
                  {refLabel(d.ref)}
                  {d.bankId ? ` · ${d.bankId}` : ""}
                </span>
              </div>
            );
          })}
          {decisions.length === 0 &&
            p.refs.map((r) => (
              <div key={refLabel(r)} className="source">
                <span className="tiny muted">{refLabel(r)}</span>
              </div>
            ))}
          <span className="tiny faint">Lēmumi nāk no jautājumu bankas. Šeit apstiprina tikai stāstu; atbilžu apstiprināšana notiek satura repozitorijā.</span>
        </div>
      </div>

      <div className="stack" style={{ gap: "0.5rem" }}>
        <label className="stack small" style={{ gap: "0.3rem" }}>
          Komentārs (obligāts, pieprasot izmaiņas)
          <textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Piemēram: saīsināt aprakstu, neminēt transportlīdzekļa tipu." />
        </label>
        <div className="row wrap">
          <button type="button" className="btn btn-olive" disabled={!open || busy} onClick={() => act(() => approveProposal(p.id, note))}>
            <Icon name="check" size={18} /> Apstiprināt
          </button>
          <button type="button" className="btn btn-secondary" disabled={!open || busy || !note.trim()} onClick={() => act(() => requestChanges(p.id, note))}>
            Pieprasīt izmaiņas
          </button>
          <button type="button" className="btn btn-danger" disabled={!open || busy} onClick={() => act(() => rejectProposal(p.id, note))}>
            Noraidīt
          </button>
          <span className="grow" />
          <button
            type="button"
            className="btn btn-primary"
            disabled={p.status !== "approved" || busy}
            title={p.status !== "approved" ? "Publicēt var tikai apstiprinātu materiālu" : undefined}
            onClick={() => act(() => publishProposal(p.id))}
          >
            Publicēt
          </button>
        </div>
        {error && (
          <p role="alert" className="small" style={{ color: "#e3a29d" }}>
            {error}
          </p>
        )}
      </div>

      <div className="stack" style={{ gap: "0.4rem" }}>
        <span className="eyebrow">Versiju vēsture</span>
        <ol style={{ listStyle: "none", padding: 0, margin: 0 }} className="stack">
          {[...p.history].reverse().map((h, i) => (
            <li key={i} className="row small" style={{ alignItems: "flex-start" }}>
              <span className="badge badge-neutral">v{h.version}</span>
              <div className="grow">
                <div>{h.note}</div>
                <div className="tiny faint">
                  {h.by} · {fmtDate(h.at)}
                </div>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

function Content() {
  return (
    <>
      <DeskHead
        title="Mācību saturs"
        sub="Saturs glabājas kā versiju faili; satura atbildīgā persona to apstiprina ar izmaiņu pieprasījumu. Melnraksti kursantiem netiek rādīti kā apstiprināti."
        right={<SimBadge>Saturs no repozitorija: simulēts</SimBadge>}
      />
      <div className="card table-wrap">
        <table>
          <thead>
            <tr>
              <th>Modulis</th>
              <th>Nosaukums</th>
              <th>Slaidi</th>
              <th>LV teksts</th>
              <th>Jautājumi</th>
              <th>Statuss</th>
            </tr>
          </thead>
          <tbody>
            {MODULES.map((m) => (
              <tr key={m.number} style={{ opacity: m.available ? 1 : 0.6 }}>
                <td>
                  <strong>{m.number}.</strong>
                </td>
                <td>{m.available ? m.title : "Nav saņemts"}</td>
                <td>{m.available ? m.slides : "—"}</td>
                <td>{m.available ? "Avots ir; teksts nav apstiprināts" : "—"}</td>
                <td>{m.number === 1 ? "4 melnraksti" : m.available ? "0" : "—"}</td>
                <td>{m.available ? <DraftBadge>Melnraksts</DraftBadge> : <span className="badge badge-neutral">Gaida verifikāciju</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted" style={{ marginTop: "1rem" }}>
        Scenāriju lēmumi atsaucas uz jautājumu bankas melnrakstiem (q-1.4-01, q-1.4-03, q-1.4-04) un slaidiem. Kamēr tie nav apstiprināti, kursants
        redz atzīmi «gaida instruktora apstiprinājumu».
      </p>
    </>
  );
}

function Analytics() {
  return (
    <>
      <DeskHead title="Kļūdas un iesaiste" sub="Tikai savas grupas dati. Kursanti ir pseidonīmi." right={<DemoBadge />} />
      <div className="kpis" style={{ marginBottom: "1rem" }}>
        <Kpi label="Aktīvi kursanti (30 d.)" value={`${ENGAGEMENT.activeLearners}/${ENGAGEMENT.enrolled}`} />
        <Kpi label="Scenāriju pabeigšana" value={`${ENGAGEMENT.completion}%`} />
        <Kpi label="Vidējais treniņš" value={`${ENGAGEMENT.avgSessionMin} min`} />
        <Kpi label="Visbiežāk kļūdainais" value="q-1.4-03" note="Žņauga novietojums" tone="crit" />
      </div>
      <section className="card stack">
        <h2>Kļūdu biežums pa tēmām</h2>
        {TOPIC_ERRORS.map((t) => (
          <div key={t.topic} className="stack" style={{ gap: "0.3rem" }}>
            <div className="row-between small">
              <span>{topicOf(t.topic).title}</span>
              <span className="muted">
                {t.rate}% · {t.attempts} mēģinājumi
              </span>
            </div>
            <Meter value={t.rate} crit={t.rate >= 35} label={`${topicOf(t.topic).title}: ${t.rate}%`} />
          </div>
        ))}
        <p className="tiny faint">Instruktora ieteikums: tēmas virs 30% ieteicams iekļaut nākamajā klātienes nodarbībā. Lēmumu pieņem instruktors.</p>
      </section>
    </>
  );
}

function Audit() {
  const { audit } = useDb();
  return (
    <>
      <DeskHead title="Audita žurnāls" sub="Katra apstiprināšana, publicēšana, atsaukšana un lomas maiņa. Ierakstus nevar labot." right={<SimBadge />} />
      <div className="card table-wrap">
        <table>
          <thead>
            <tr>
              <th>Laiks</th>
              <th>Kas</th>
              <th>Darbība</th>
              <th>Objekts</th>
            </tr>
          </thead>
          <tbody>
            {audit.map((a) => (
              <tr key={a.id}>
                <td className="small muted">{fmtDate(a.at)}</td>
                <td>{a.actor}</td>
                <td>{a.action}</td>
                <td>
                  <code style={{ background: "var(--surface-2)", color: "var(--text)" }}>{a.target}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
