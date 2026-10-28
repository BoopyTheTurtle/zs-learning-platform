import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { decisionsFor, recordAttempt, topicOf, useDb, weakTopics } from "../api";
import { PHASE_LABEL, SCENARIO, refLabel } from "../data/content";
import type { Decision } from "../data/types";
import { DraftBadge, Icon, MarchRail, PhaseTabs, SceneArt, SourceRef } from "../ui";

interface Run {
  topic: string | null;
  index: number;
  chosen: Record<string, string>;
  stage: "intro" | "decide" | "feedback" | "done";
}

// Survives a trip to the AI tutor and back, and a reload, within the tab session.
const RUN_KEY = "zs.demo.run";

function readRun(): Run | null {
  try {
    return JSON.parse(sessionStorage.getItem(RUN_KEY) ?? "null") as Run | null;
  } catch {
    return null;
  }
}

function writeRun(run: Run | null): void {
  try {
    if (run) sessionStorage.setItem(RUN_KEY, JSON.stringify(run));
    else sessionStorage.removeItem(RUN_KEY);
  } catch {
    // Storage blocked: the run lasts for this page view.
  }
}

export default function ScenarioScreen() {
  const [params] = useSearchParams();
  const topic = params.get("tema");
  const navigate = useNavigate();
  const [run, setRun] = useState<Run>(() => {
    const saved = readRun();
    return saved && saved.topic === topic && saved.stage !== "done" ? saved : { topic, index: 0, chosen: {}, stage: "intro" };
  });
  const [pick, setPick] = useState<string | null>(null);

  useEffect(() => {
    writeRun(run);
  }, [run]);

  const decisions = decisionsFor(topic);
  const d = decisions[run.index];
  const left = Math.max(1, decisions.length - run.index);

  function exit() {
    writeRun(null);
    navigate("/demo/m");
  }

  function confirm() {
    if (!pick) return;
    recordAttempt({ decisionId: d.id, topic: d.topic, chosen: pick, correct: pick === d.sourceKey, at: new Date().toISOString(), kind: "scenario" });
    setRun({ ...run, chosen: { ...run.chosen, [d.id]: pick }, stage: "feedback" });
    setPick(null);
  }

  function next() {
    if (run.index + 1 >= decisions.length) setRun({ ...run, stage: "done" });
    else setRun({ ...run, index: run.index + 1, stage: "decide" });
  }

  const title = topic ? `Treniņš: ${topicOf(topic).title}` : SCENARIO.title;

  return (
    <>
      <header className="app-bar">
        <button type="button" className="icon-btn" aria-label="Pārtraukt treniņu" onClick={exit}>
          <Icon name="close" />
        </button>
        <div className="grow stack" style={{ gap: 4 }}>
          <span className="small" style={{ fontWeight: 650, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
            {title}
          </span>
          <div className="progress-steps" aria-label={`Lēmums ${run.index + 1} no ${decisions.length}`}>
            {decisions.map((x, i) => (
              <i key={x.id} className={i < run.index || (i === run.index && run.stage !== "decide" && run.stage !== "intro") || run.stage === "done" ? "done" : i === run.index ? "now" : ""} />
            ))}
          </div>
        </div>
        <span className="tiny muted" style={{ whiteSpace: "nowrap" }}>
          {run.stage === "done" ? "Gatavs" : `~${left} min`}
        </span>
      </header>

      {run.stage === "intro" && <Intro key="intro" onStart={() => setRun({ ...run, stage: "decide" })} topic={topic} count={decisions.length} />}
      {run.stage === "decide" && d && <DecisionView key={`d-${d.id}`} d={d} pick={pick} setPick={setPick} onConfirm={confirm} index={run.index} done={decisions.slice(0, run.index)} />}
      {run.stage === "feedback" && d && <Feedback key={`f-${d.id}`} d={d} chosen={run.chosen[d.id]} last={run.index + 1 >= decisions.length} onNext={next} />}
      {run.stage === "done" && <Debrief decisions={decisions} chosen={run.chosen} onAgain={() => setRun({ topic, index: 0, chosen: {}, stage: "intro" })} />}
    </>
  );
}

function Intro({ onStart, topic, count }: { onStart: () => void; topic: string | null; count: number }) {
  return (
    <>
      <div className="phone-scroll stack-lg">
        <div className="card stack" style={{ padding: 0, overflow: "hidden" }}>
          <SceneArt phase="CUF" />
          <div className="stack" style={{ padding: "0 1rem 1rem" }}>
            <span className="eyebrow">Situācija</span>
            <p style={{ fontSize: "1.05rem" }}>{SCENARIO.intro}</p>
          </div>
        </div>
        <div className="stack small muted">
          <span className="row">
            <Icon name="list" size={18} /> {count} lēmumi, viens uz ekrāna
          </span>
          <span className="row">
            <Icon name="clock" size={18} /> Apmēram {Math.max(2, count)} minūtes
          </span>
          <span className="row">
            <Icon name="info" size={18} /> Prakse netiek vērtēta. Pēc kļūdas vienkārši turpini.
          </span>
        </div>
        <p className="tiny faint">
          Situācijas stāstu var sagatavot AI; lēmumus un atbildes nosaka tikai mācību materiāls. {topic ? "Treniņš vērsts uz vienu tēmu." : ""}
        </p>
      </div>
      <Footer>
        <button type="button" className="btn btn-primary btn-block" onClick={onStart}>
          Sākt
        </button>
      </Footer>
    </>
  );
}

function DecisionView({ d, pick, setPick, onConfirm, index, done }: { d: Decision; pick: string | null; setPick: (id: string) => void; onConfirm: () => void; index: number; done: Decision[] }) {
  return (
    <>
      <div className="phone-scroll stack-lg">
        <div className="stack" style={{ gap: "0.5rem" }}>
          <PhaseTabs phase={d.phase} />
          <MarchRail current={d.phase === "TACEVAC" ? undefined : d.march} done={done.map((x) => x.march ?? "")} />
        </div>
        <div className="card stack" style={{ padding: 0, overflow: "hidden" }}>
          {/* Art only on the first step, so the answers stay above the fold on a phone. */}
          {index === 0 ? <SceneArt phase={d.phase} /> : null}
          <div className="stack" style={{ padding: "0.9rem 1rem 1rem", gap: "0.4rem" }}>
            <span className="eyebrow">{PHASE_LABEL[d.phase]}</span>
            <p>{d.situation}</p>
          </div>
        </div>
        <h2 style={{ fontSize: "1.3rem" }}>{d.question}</h2>
        <div className="stack" role="radiogroup" aria-label={d.question}>
          {d.options.map((o, i) => (
            <button key={o.id} type="button" role="radio" aria-checked={pick === o.id} className={`answer${pick === o.id ? " selected" : ""}`} onClick={() => setPick(o.id)}>
              <span className="key">{String.fromCharCode(65 + i)}</span>
              {o.text}
            </button>
          ))}
        </div>
      </div>
      <Footer>
        <button type="button" className="btn btn-primary btn-block" disabled={!pick} onClick={onConfirm}>
          Apstiprināt izvēli
        </button>
      </Footer>
    </>
  );
}

function Feedback({ d, chosen, last, onNext }: { d: Decision; chosen: string; last: boolean; onNext: () => void }) {
  const navigate = useNavigate();
  const match = chosen === d.sourceKey;
  const mine = d.options.find((o) => o.id === chosen);
  const key = d.options.find((o) => o.id === d.sourceKey);
  // "Turpināt" sits where "Apstiprināt izvēli" was: hold it briefly so a double tap cannot skip the feedback.
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setReady(true), 700);
    return () => clearTimeout(t);
  }, []);
  return (
    <>
      <div className="phone-scroll stack-lg">
        <div className="row" style={{ gap: "0.75rem" }}>
          <span
            style={{
              display: "grid",
              placeItems: "center",
              width: 44,
              height: 44,
              borderRadius: 12,
              background: match ? "var(--olive)" : "var(--surface-3)",
              color: match ? "var(--text)" : "var(--sand)",
            }}
          >
            <Icon name={match ? "check" : "arrow"} />
          </span>
          <div>
            <h1 style={{ fontSize: "1.3rem" }}>{match ? "Atbilst mācību materiālam" : "Šoreiz citādi nekā materiālā"}</h1>
            <p className="small muted">{match ? "Labs lēmums. Turpini tādā pašā garā." : "Tā ir prakse. Apskati avotu un turpini."}</p>
          </div>
        </div>

        <div className="stack" style={{ gap: "0.5rem" }}>
          <span className="eyebrow">Tava izvēle</span>
          <div className={`answer ${match ? "is-key" : "is-miss"}`} aria-disabled="true">
            {mine?.text}
          </div>
          {!match && (
            <>
              <span className="eyebrow" style={{ marginTop: "0.4rem" }}>
                Atbilde pēc mācību materiāla
              </span>
              <div className="answer is-key" aria-disabled="true">
                {key?.text}
              </div>
            </>
          )}
          <div className="row wrap">
            <DraftBadge>Atbilde: melnraksts, gaida instruktora apstiprinājumu</DraftBadge>
          </div>
        </div>

        <div className="stack" style={{ gap: "0.5rem" }}>
          <span className="eyebrow">Instruktora apstiprināts skaidrojums</span>
          {d.approvedExplanation ? (
            <p>{d.approvedExplanation}</p>
          ) : (
            <div className="placeholder small">Skaidrojums vēl nav apstiprināts. Līdz tam skaties avota citātu zemāk.</div>
          )}
        </div>

        <SourceRef refs={[d.ref]} quote={d.quote} />
        {d.bankId && <span className="tiny faint">Jautājumu banka: {d.bankId} (melnraksts)</span>}
      </div>
      <Footer>
        <div className="stack" style={{ gap: "0.5rem" }}>
          <button type="button" className="btn btn-secondary btn-block" onClick={() => navigate(`/demo/m/ai?lemums=${d.id}`)}>
            <Icon name="chat" size={18} /> Uzdot jautājumu AI instruktoram
          </button>
          <button type="button" className="btn btn-primary btn-block" disabled={!ready} onClick={onNext}>
            {last ? "Pabeigt" : "Turpināt"}
          </button>
        </div>
      </Footer>
    </>
  );
}

function Debrief({ decisions, chosen, onAgain }: { decisions: Decision[]; chosen: Record<string, string>; onAgain: () => void }) {
  const { attempts } = useDb();
  const matched = decisions.filter((d) => chosen[d.id] === d.sourceKey).length;
  const weak = weakTopics(attempts);
  return (
    <>
      <div className="phone-scroll stack-lg">
        <div className="stack" style={{ paddingTop: "0.5rem" }}>
          <span className="eyebrow">Treniņš pabeigts</span>
          <h1>
            {matched} no {decisions.length} lēmumiem atbilst materiālam
          </h1>
          <p className="muted small">Scenāriji ir prakse, un tie netiek vērtēti. Kļūdas palīdz izvēlēties nākamo treniņu.</p>
        </div>
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {decisions.map((d) => {
            const ok = chosen[d.id] === d.sourceKey;
            return (
              <li key={d.id} className="card row" style={{ padding: "0.75rem 0.9rem" }}>
                <span style={{ color: ok ? "var(--olive-light)" : "var(--sand)" }}>
                  <Icon name={ok ? "check" : "sync"} size={20} />
                </span>
                <div className="grow">
                  <strong className="small">{topicOf(d.topic).title}</strong>
                  <div className="tiny faint">{refLabel(d.ref)}</div>
                </div>
              </li>
            );
          })}
        </ul>
        {weak.length > 0 && (
          <Link to="/demo/m/temas" className="card card-link row-between">
            <div>
              <strong>Tēmas, kuras jāatkārto</strong>
              <div className="small muted">{weak.length} tēmas · personalizēti ieteikumi</div>
            </div>
            <Icon name="arrow" size={18} />
          </Link>
        )}
      </div>
      <Footer>
        <div className="stack" style={{ gap: "0.5rem" }}>
          <Link to="/demo/m/temas" className="btn btn-primary btn-block">
            Skatīt ieteikumus
          </Link>
          <button type="button" className="btn btn-ghost btn-block" onClick={onAgain}>
            Atkārtot scenāriju
          </button>
        </div>
      </Footer>
    </>
  );
}

function Footer({ children }: { children: React.ReactNode }) {
  return <div style={{ padding: "0.75rem 1rem 1rem", borderTop: "1px solid var(--line)", background: "var(--bg)" }}>{children}</div>;
}
