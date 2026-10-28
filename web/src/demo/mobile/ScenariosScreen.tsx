import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { SCENARIOS, type Step } from "../data/course";
import { findLesson as lessonById } from "../courseStore";
import { evaluate, saveRun, useLearn, type Evaluation } from "../learn";
import { Icon, SimBadge, Topo } from "../ui";
import { AppBar } from "./MobileShell";

/** Training scenarios: generated situations, played in levels, with feedback at the end. */
export default function ScenariosScreen() {
  const s = useLearn();
  return (
    <>
      <AppBar title="Scenāriji" />
      <div className="phone-scroll stack-lg">
        <p className="small muted">
          Situācija attīstās soli pa solim: notiek kaut kas, tu izlem, ko dari, situācija turpinās. Dažiem jautājumiem ir varianti, citiem atbildi pats. Atgriezenisko
          saiti saņem beigās.
        </p>
        {SCENARIOS.map((sc) => {
          const runs = s.runs.filter((r) => r.scenario === sc.id);
          const last = runs[runs.length - 1];
          return (
            <section key={sc.id} className="panel-box">
              <Topo seed={13} height={56} label={`${sc.modules.map((n) => `${n}.`).join(", ")} modulis`} />
              <div className="stack" style={{ gap: "0.3rem" }}>
                <span className="eyebrow">Scenārijs · {sc.levels.reduce((a, l) => a + l.steps.length, 0)} lēmumi · {sc.modules.map((n) => `${n}.`).join(", ")} modulis</span>
                <h2 style={{ fontSize: "1.35rem" }}>{sc.title}</h2>
                <p className="small muted">{sc.summary}</p>
              </div>
              {last && <p className="small muted">Pēdējais rezultāts: {last.pct}% · {last.date.split("-").reverse().join(".")}</p>}
              <Link to={`/demo/m/scenariji/${sc.id}`} className="btn btn-primary btn-block">
                {last ? "Iziet vēlreiz" : "Sākt scenāriju"}
                <span className="arrow-box">
                  <Icon name="arrow" size={14} />
                </span>
              </Link>
            </section>
          );
        })}
      </div>
    </>
  );
}

type Reply = { kind: "choice"; i: number } | { kind: "text"; text: string; ev: Evaluation };

export function ScenarioPlayer() {
  const { id = "" } = useParams();
  const sc = SCENARIOS.find((x) => x.id === id);
  const [replies, setReplies] = useState<Reply[]>([]);
  const [text, setText] = useState("");
  const [pick, setPick] = useState<number | null>(null);
  const [submitted, setSubmitted] = useState(false);
  if (!sc) return <AppBar title="Scenārijs nav atrasts" back="/demo/m/scenariji" />;

  // Levels shape the story internally; the learner sees one continuous situation.
  const steps = sc.levels.flatMap((l) => l.steps);
  const again = () => {
    setReplies([]);
    setSubmitted(false);
    setPick(null);
  };
  if (submitted) return <Debrief title={sc.title} steps={steps} replies={replies} onAgain={again} />;

  const k = replies.length;
  const step = steps[k];
  const last = k === steps.length - 1;

  function answer(r: Reply) {
    const next = [...replies, r];
    setReplies(next);
    setText("");
    setPick(null);
    if (next.length === steps.length) {
      // Evaluated and saved only once, when the learner submits at the end.
      const pct = Math.round(next.reduce((a, x, i) => a + (x.kind === "choice" ? (x.i === steps[i].a ? 100 : 0) : x.ev.pct), 0) / steps.length);
      const missed = next.flatMap((x, i) => (x.kind === "choice" ? (x.i === steps[i].a ? [] : steps[i].rubric.map((c) => c.lesson)) : x.ev.miss.map((c) => c.lesson)));
      const logs = next.map((x, i) =>
        x.kind === "choice"
          ? { q: steps[i].q, answer: steps[i].o[x.i], pct: x.i === steps[i].a ? 100 : 0, note: x.i === steps[i].a ? "" : `Pareizi: ${steps[i].o[steps[i].a]}` }
          : { q: steps[i].q, answer: x.text, pct: x.ev.pct, note: x.ev.miss.map((c) => `Trūkst: ${c.label}`).join("; ") },
      );
      saveRun({ scenario: sc!.id, pct, missed: [...new Set(missed)], steps: logs });
      setSubmitted(true);
    }
  }

  return (
    <>
      <AppBar title={sc.title} back="/demo/m/scenariji" />
      <div className="phone-scroll stack-lg">
        <div className="progress-steps" aria-label={`Lēmums ${k + 1} no ${steps.length}`}>
          {steps.map((_, i) => (
            <i key={i} className={i < k ? "done" : i === k ? "now" : ""} />
          ))}
        </div>

        <div className="situation">
          <span className="eyebrow">Situācija</span>
          <p>{step.sit}</p>
        </div>
        <h2 style={{ fontSize: "1.25rem" }}>{step.mode === "choice" ? step.q.replace(/ un kāpēc\?$/, "?") : step.q}</h2>

        {step.mode === "choice" ? (
          <div className="stack" role="group" aria-label={step.q}>
            {step.o.map((o, i) => (
              <button
                key={o}
                type="button"
                className={`answer${pick === i ? " selected" : ""}`}
                aria-pressed={pick === i}
                onClick={() => (last ? setPick(i) : answer({ kind: "choice", i }))}
              >
                <span className="key">{String.fromCharCode(65 + i)}</span>
                {o}
              </button>
            ))}
          </div>
        ) : (
          <div className="stack">
            <textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="Apraksti, ko dari un kāpēc…" rows={5} aria-label="Tava atbilde" />
            <div className="row-between">
              <button type="button" className="btn btn-secondary btn-sm" disabled title="Lokāla runas atpazīšana vēl nav pieslēgta">
                <Icon name="chat" size={16} /> Atbildēt ar balsi
              </button>
              <SimBadge>Balss: drīzumā</SimBadge>
            </div>
          </div>
        )}

        {(step.mode === "text" || last) && (
          <button
            type="button"
            className="btn btn-primary btn-block"
            disabled={step.mode === "text" ? text.trim().length < 3 : pick === null}
            onClick={() => answer(step.mode === "text" ? { kind: "text", text, ev: evaluate(step, text) } : { kind: "choice", i: pick! })}
          >
            {last ? "Iesniegt un saņemt vērtējumu" : "Tālāk"}
            <span className="arrow-box">
              <Icon name="arrow" size={14} />
            </span>
          </button>
        )}
      </div>
    </>
  );
}

function Debrief({ title, steps, replies, onAgain }: { title: string; steps: Step[]; replies: Reply[]; onAgain: () => void }) {
  const score = (r: Reply, s: Step) => (r.kind === "choice" ? (r.i === s.a ? 100 : 0) : r.ev.pct);
  const pct = Math.round(replies.reduce((a, r, i) => a + score(r, steps[i]), 0) / steps.length);
  return (
    <>
      <AppBar title="Atgriezeniskā saite" back="/demo/m/scenariji" />
      <div className="phone-scroll stack-lg">
        <div className="stack" style={{ gap: "0.3rem" }}>
          <span className="eyebrow">{title}</span>
          <span className="figure" style={{ fontSize: "2.4rem", color: pct >= 70 ? "var(--accent)" : "var(--amber)" }}>
            {pct}
            <small>%</small>
          </span>
          <p className="small muted">Izlaistās tēmas ir pievienotas sarakstam "Jāatkārto" sākumlapā.</p>
        </div>
        <div className="row wrap">
          <SimBadge>AI vērtējums: simulēts pēc kursa kritērijiem</SimBadge>
        </div>

        {steps.map((s, i) => {
          const r = replies[i];
          return (
            <section key={i} className="debrief stack" style={{ gap: "0.6rem" }}>
              <div className="row-between">
                <span className="eyebrow">Lēmums {i + 1}</span>
                <span className="mono small" style={{ color: score(r, s) >= 70 ? "var(--accent)" : "var(--amber)" }}>
                  {score(r, s)}%
                </span>
              </div>
              <p style={{ fontWeight: 500 }}>{s.q}</p>
              <p className="small muted">Tava atbilde: {r.kind === "choice" ? s.o[r.i] : `«${r.text}»`}</p>
              {r.kind === "choice" ? (
                r.i === s.a ? (
                  <p className="small good">Labi: {s.fb}</p>
                ) : (
                  <>
                    <p className="small bad">Pareizi būtu: {s.o[s.a]}</p>
                    <p className="small">{s.fb}</p>
                  </>
                )
              ) : (
                <>
                  {r.ev.hit.map((c) => (
                    <p key={c.label} className="small good">
                      Labi: {c.label}
                    </p>
                  ))}
                  {r.ev.miss.map((c) => (
                    <p key={c.label} className="small bad">
                      Trūkst: {c.label}. <span className="muted">{c.explain}</span>
                    </p>
                  ))}
                  {r.ev.pitfalls.map((p) => (
                    <p key={p} className="small bad">
                      Kļūda: {p}
                    </p>
                  ))}
                  {r.ev.miss[0] && <p className="small follow">Padomā: {r.ev.miss[0].follow}</p>}
                </>
              )}
              <span className="src-line">Avots: {s.src}</span>
              {(r.kind === "choice" ? r.i !== s.a : r.ev.miss.length > 0) && (
                <Link to={`/demo/m/macibas/${(r.kind === "text" ? r.ev.miss[0] : s.rubric[0]).lesson}`} className="small" style={{ textDecoration: "underline" }}>
                  Atkārtot nodarbību {(r.kind === "text" ? r.ev.miss[0] : s.rubric[0]).lesson} {lessonById((r.kind === "text" ? r.ev.miss[0] : s.rubric[0]).lesson)?.title}
                </Link>
              )}
            </section>
          );
        })}

        <button type="button" className="btn btn-primary btn-block" onClick={onAgain}>
          Iziet vēlreiz
        </button>
        <Link to="/demo/m" className="btn btn-secondary btn-block">
          Uz sākumu
        </Link>
      </div>
    </>
  );
}
