import { useState } from "react";
import { Link } from "react-router-dom";
import { useCourse } from "../courseStore";
import { SCENARIOS } from "../data/course";
import { PASS, useLearn, type AnswerLog } from "../learn";
import { AppBar } from "./MobileShell";

const fmt = (d: string) => d.split("-").reverse().join(".");

/** One answer on two short lines: what you said, and the right answer if it differs. */
function AnswerRow({ a }: { a: AnswerLog }) {
  return (
    <li className={a.ok ? "ok" : "miss"}>
      <p className="q">{a.q}</p>
      {a.ok ? (
        <p className="a good-text">Tu: {a.chosen}</p>
      ) : (
        <>
          <p className="a wrong">Tu: {a.chosen}</p>
          <p className="a right">Pareizi: {a.right}</p>
          <Link to={`/demo/m/macibas/${a.lesson}`} className="reread">
            Pārlasīt {a.lesson} →
          </Link>
        </>
      )}
    </li>
  );
}

/** The learner's record, mistakes first: module tests, scenario decisions, questions to the AI helper. */
export default function HistoryScreen() {
  const s = useLearn();
  const { course } = useCourse();
  const [onlyMistakes, setOnlyMistakes] = useState(true);
  const tests = course.flatMap((m) => (s.moduleTests[m.n] ? [{ m, t: s.moduleTests[m.n] }] : []));
  const mistakes = tests.reduce((a, { t }) => a + (t.answers ?? []).filter((x) => !x.ok).length, 0);
  const runs = [...s.runs].reverse();
  const asks = [...s.asks].reverse();

  return (
    <>
      <AppBar title="Atbildes un kļūdas" back="/demo/m" />
      <div className="phone-scroll stack-lg">
        <div className="stat-row">
          <div>
            <span className="eyebrow">Kļūdas</span>
            <span className="figure" style={{ color: mistakes ? "var(--flag)" : "var(--accent)" }}>
              {mistakes}
            </span>
          </div>
          <div>
            <span className="eyebrow">Testi</span>
            <span className="figure">
              {tests.length}
              <small>/{course.length}</small>
            </span>
          </div>
        </div>

        <div className="chips" role="group" aria-label="Rādīt">
          <button type="button" className={onlyMistakes ? "on" : ""} onClick={() => setOnlyMistakes(true)}>
            Tikai kļūdas
          </button>
          <button type="button" className={!onlyMistakes ? "on" : ""} onClick={() => setOnlyMistakes(false)}>
            Visas atbildes
          </button>
        </div>

        <section className="stack" style={{ gap: "0.6rem" }}>
          <h2>Moduļu testi</h2>
          {tests.length === 0 && <p className="small muted">Neviens moduļa tests vēl nav kārtots.</p>}
          {tests.map(({ m, t }) => {
            const all = t.answers ?? [];
            const shown = onlyMistakes ? all.filter((a) => !a.ok) : all;
            const wrong = all.filter((a) => !a.ok).length;
            return (
              <div key={m.n} className="result-block">
                <div className="result-head">
                  <span className="grow">
                    {m.n}. modulis
                    <small>
                      {m.title} · {fmt(t.date)}
                    </small>
                  </span>
                  <span className="mono" style={{ color: t.pct >= PASS ? "var(--accent)" : "var(--flag)" }}>
                    {t.pct}%
                  </span>
                </div>
                {shown.length === 0 ? (
                  <p className="small muted" style={{ padding: "0 1rem 0.9rem" }}>
                    {wrong === 0 ? "Visas atbildes pareizas." : "Nav ko rādīt."}
                  </p>
                ) : (
                  <ol className="answer-list">
                    {shown.map((a, i) => (
                      <AnswerRow key={i} a={a} />
                    ))}
                  </ol>
                )}
              </div>
            );
          })}
        </section>

        <section className="stack" style={{ gap: "0.6rem" }}>
          <h2>Scenāriji</h2>
          {runs.length === 0 && <p className="small muted">Neviens scenārijs vēl nav iziets.</p>}
          {runs.map((r, i) => {
            const steps = (r.steps ?? []).filter((st) => !onlyMistakes || st.pct < PASS);
            return (
              <div key={i} className="result-block">
                <div className="result-head">
                  <span className="grow">
                    {SCENARIOS.find((x) => x.id === r.scenario)?.title}
                    <small>{fmt(r.date)}</small>
                  </span>
                  <span className="mono" style={{ color: r.pct >= PASS ? "var(--accent)" : "var(--flag)" }}>
                    {r.pct}%
                  </span>
                </div>
                {steps.length > 0 && (
                  <ol className="answer-list">
                    {steps.map((st, k) => (
                      <li key={k} className={st.pct >= PASS ? "ok" : "miss"}>
                        <p className="q">{st.q}</p>
                        <p className={`a${st.pct >= PASS ? "" : " wrong"}`}>Tu: {st.answer}</p>
                        {st.note && <p className="a right">{st.note}</p>}
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            );
          })}
        </section>

        <section className="stack" style={{ gap: "0.6rem" }}>
          <h2>Jautājumi AI palīgam</h2>
          {asks.length === 0 ? (
            <p className="small muted">Vēl nav jautājumu.</p>
          ) : (
            <div className="list-rows">
              {asks.map((a, i) => (
                <div key={i}>
                  <span className="grow">{a.q}</span>
                  <span className="tiny" style={{ color: a.answered ? "var(--accent)" : "var(--flag)" }}>
                    {a.answered ? "atbildēts" : "avotos nav"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </>
  );
}
