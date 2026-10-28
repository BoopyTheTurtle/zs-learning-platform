import { Link } from "react-router-dom";
import { useCourse } from "../courseStore";
import { SCENARIOS } from "../data/course";
import { moduleProgress, PASS, useLearn } from "../learn";
import { AppBar } from "./MobileShell";

const fmt = (d: string) => d.split("-").reverse().join(".");

/** The learner's own record: reading, every test answer, scenario decisions, questions to the AI helper. */
export default function HistoryScreen() {
  const s = useLearn();
  const { course } = useCourse();
  const runs = [...s.runs].reverse();
  const asks = [...s.asks].reverse();

  return (
    <>
      <AppBar title="Mans progress" back="/demo/m" />
      <div className="phone-scroll stack-lg">
        <section className="stack" style={{ gap: "0.6rem" }}>
          <h2>Mācības</h2>
          <div className="list-rows">
            {course.map((m) => {
              const p = moduleProgress(m, s);
              return (
                <div key={m.n} className="modrow">
                  <span className="grow stack" style={{ gap: "0.35rem" }}>
                    <span>
                      {m.n}. modulis · {m.title}
                    </span>
                    <span className="bar">
                      <span style={{ width: `${(p.read / p.total) * 100}%` }} />
                    </span>
                  </span>
                  <span className="tiny faint">
                    {p.read}/{p.total} izlasītas
                  </span>
                </div>
              );
            })}
          </div>
        </section>

        <section className="stack" style={{ gap: "0.6rem" }}>
          <h2>Moduļu testi</h2>
          {course.every((m) => !s.moduleTests[m.n]) && <p className="small muted">Neviens moduļa tests vēl nav kārtots.</p>}
          {course.map((m) => {
            const t = s.moduleTests[m.n];
            if (!t) return null;
            const wrong = (t.answers ?? []).filter((a) => !a.ok);
            return (
              <details key={m.n} className="log" open={wrong.length > 0}>
                <summary>
                  <span className="grow">
                    {m.n}. modulis · {fmt(t.date)}
                  </span>
                  <span style={{ color: t.pct >= PASS ? "var(--accent)" : "var(--flag)" }}>{t.pct}%</span>
                </summary>
                {t.answers ? (
                  <ol className="answers">
                    {t.answers.map((a, i) => (
                      <li key={i} className={a.ok ? "ok" : "miss"}>
                        <p>{a.q}</p>
                        <p className="small">
                          Tava atbilde: <b>{a.chosen}</b>
                        </p>
                        {!a.ok && (
                          <p className="small">
                            Pareizi: <b>{a.right}</b> ·{" "}
                            <Link to={`/demo/m/macibas/${a.lesson}`} style={{ textDecoration: "underline" }}>
                              pārlasīt {a.lesson}
                            </Link>
                          </p>
                        )}
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="small muted">Atbildes šim testam nav saglabātas.</p>
                )}
              </details>
            );
          })}
        </section>

        <section className="stack" style={{ gap: "0.6rem" }}>
          <h2>Scenāriji</h2>
          {runs.length === 0 && <p className="small muted">Neviens scenārijs vēl nav iziets.</p>}
          {runs.map((r, i) => (
            <details key={i} className="log">
              <summary>
                <span className="grow">
                  {SCENARIOS.find((x) => x.id === r.scenario)?.title} · {fmt(r.date)}
                </span>
                <span style={{ color: r.pct >= PASS ? "var(--accent)" : "var(--flag)" }}>{r.pct}%</span>
              </summary>
              <ol className="answers">
                {(r.steps ?? []).map((st, k) => (
                  <li key={k} className={st.pct >= PASS ? "ok" : "miss"}>
                    <p>{st.q}</p>
                    <p className="small">
                      Tava atbilde: <b>{st.answer}</b> · {st.pct}%
                    </p>
                    {st.note && <p className="small">{st.note}</p>}
                  </li>
                ))}
              </ol>
            </details>
          ))}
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
