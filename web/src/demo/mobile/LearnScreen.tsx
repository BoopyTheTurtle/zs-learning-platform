import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { COURSE, lessonById, LESSONS, type Question } from "../data/course";
import { markRead, moduleProgress, PASS, saveModuleTest, saveTest, useLearn } from "../learn";
import { DraftBadge, Icon } from "../ui";
import { AppBar } from "./MobileShell";

/** A small survey mark instead of a tick: filled = done, ring = started, empty = not yet. */
function Mark({ state }: { state: "done" | "low" | "none" }) {
  return <i className={`mark mark-${state}`} aria-hidden="true" />;
}

function testState(pct: number | undefined): "done" | "low" | "none" {
  return pct === undefined ? "none" : pct >= PASS ? "done" : "low";
}

/** Course page, Moodle-like: module → lessons, each with Read and Test, plus a module test. */
export default function LearnScreen() {
  const s = useLearn();
  return (
    <>
      <AppBar title="Mācības" />
      <div className="phone-scroll stack-lg">
        <p className="small muted">
          3 moduļi no LV TCCC kursa. Katrā nodarbībā vispirms izlasi vielu, tad pildi īsu testu. Moduļa testu vari kārtot jebkurā brīdī.
        </p>
        {COURSE.map((m) => {
          const p = moduleProgress(m, s);
          return (
            <section key={m.n} className="module" aria-label={`${m.n}. modulis`}>
              <header>
                <span className="eyebrow">
                  {m.n}. modulis · {m.code}
                </span>
                <h2>{m.title}</h2>
                <div className="row small muted" style={{ gap: "1rem" }}>
                  <span>
                    Izlasīts {p.read}/{p.total}
                  </span>
                  <span>Testi {p.avg === null ? "—" : `${p.avg}%`}</span>
                </div>
              </header>
              <ol className="lessons">
                {m.lessons.map((l) => {
                  const t = s.tests[l.id]?.pct;
                  return (
                    <li key={l.id}>
                      <Link to={`/demo/m/macibas/${l.id}`}>
                        <span className="mono faint">{l.id}</span>
                        <span className="grow">{l.title}</span>
                        <span className="acts">
                          <span title="Lasīts">
                            <Mark state={s.read[l.id] ? "done" : "none"} /> Lasīt
                          </span>
                          <span title="Tests">
                            <Mark state={testState(t)} /> {t === undefined ? "Tests" : `${t}%`}
                          </span>
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ol>
              <Link to={`/demo/m/macibas/modulis/${m.n}`} className="module-test">
                {p.moduleTest ? `Moduļa tests · ${p.moduleTest.pct}% · kārtot vēlreiz` : `Moduļa tests · ${m.lessons.reduce((a, l) => a + l.qs.length, 0)} jautājumi`}
                <Icon name="arrow" size={16} />
              </Link>
            </section>
          );
        })}
      </div>
    </>
  );
}

/** One lesson on one scrolling page: content first, then its test right below. */
export function LessonScreen() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const lesson = lessonById(id);
  const testRef = useRef<HTMLDivElement>(null);

  // Reaching the test counts as having read the lesson: no separate "done reading" button.
  useEffect(() => {
    const el = testRef.current;
    if (!el || !lesson) return;
    const io = new IntersectionObserver((e) => e[0].isIntersecting && markRead(lesson.id), { threshold: 0.1 });
    io.observe(el);
    return () => io.disconnect();
  }, [lesson]);

  if (!lesson) return <AppBar title="Nodarbība nav atrasta" back="/demo/m/macibas" />;
  const idx = LESSONS.findIndex((l) => l.id === lesson.id);
  const next = LESSONS[idx + 1];

  return (
    <>
      <AppBar title={`${lesson.id} ${lesson.title}`} back="/demo/m/macibas" />
      <div className="phone-scroll stack-lg">
        <div className="stack" style={{ gap: "0.35rem" }}>
          <span className="eyebrow">
            {lesson.module.n}. modulis · {lesson.module.title} · ~{lesson.min} min
          </span>
          <p className="keypoint">{lesson.key}</p>
        </div>

        {lesson.secs.map((sec, i) => (
          <section key={i} id={`sec-${i}`} className="lesson-sec">
            <h2>
              <span className="mono">{i + 1}/{lesson.secs.length}</span>
              {sec.h}
            </h2>
            {sec.p && <Paragraph text={sec.p} />}
            {sec.li && (
              <ul>
                {sec.li.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            )}
            <span className="src-line">
              Avots: {lesson.module.code} · {lesson.module.title} · {sec.slide}
            </span>
          </section>
        ))}
        <DraftBadge>Saturs: melnraksts, gaida instruktora apstiprinājumu</DraftBadge>

        <div ref={testRef}>
          <Quiz
            key={lesson.id}
            title={`Tests · ${lesson.qs.length} ${lesson.qs.length === 1 ? "jautājums" : "jautājumi"}`}
            questions={lesson.qs.map((q) => ({ q, sec: lesson.secs[q.sec] && { idx: q.sec, h: lesson.secs[q.sec].h } }))}
            onDone={(pct) => saveTest(lesson.id, pct)}
            after={
              next ? (
                <button type="button" className="btn btn-primary btn-block" onClick={() => navigate(`/demo/m/macibas/${next.id}`)}>
                  Nākamā: {next.id} {next.title}
                  <span className="arrow-box">
                    <Icon name="arrow" size={14} />
                  </span>
                </button>
              ) : (
                <Link to="/demo/m/macibas" className="btn btn-primary btn-block">
                  Uz kursu
                </Link>
              )
            }
          />
        </div>
      </div>
    </>
  );
}

/** Long paragraphs read better as short points: one sentence per bullet. */
function Paragraph({ text }: { text: string }) {
  const parts = text.split(/(?<=[.!])\s+(?=[A-ZĀČĒĢĪĶĻŅŠŪŽ“"«])/);
  if (parts.length < 2) return <p>{text}</p>;
  return (
    <ul>
      {parts.map((x) => (
        <li key={x}>{x}</li>
      ))}
    </ul>
  );
}

/** A module test: every question of the module's lessons. */
export function ModuleTestScreen() {
  const { n = "" } = useParams();
  const m = COURSE.find((x) => String(x.n) === n);
  if (!m) return <AppBar title="Modulis nav atrasts" back="/demo/m/macibas" />;
  return (
    <>
      <AppBar title={`${m.n}. moduļa tests`} back="/demo/m/macibas" />
      <div className="phone-scroll stack-lg">
        <p className="small muted">{m.title}. Jautājumi no visām moduļa nodarbībām; pēc katras atbildes redzi, kur to lasīt.</p>
        <Quiz
          title={`${m.lessons.reduce((a, l) => a + l.qs.length, 0)} jautājumi`}
          questions={m.lessons.flatMap((l) => l.qs.map((q) => ({ q, sec: { idx: q.sec, h: `${l.id} ${l.title}`, lesson: l.id } })))}
          onDone={(pct) => saveModuleTest(m.n, pct)}
          after={
            <Link to="/demo/m/macibas" className="btn btn-primary btn-block">
              Uz kursu
            </Link>
          }
        />
      </div>
    </>
  );
}

interface QuizItem {
  q: Question;
  sec?: { idx: number; h: string; lesson?: string };
}

/** Questions one after another on the page; one tap answers and shows right or wrong at once. */
function Quiz({ title, questions, onDone, after }: { title: string; questions: QuizItem[]; onDone: (pct: number) => void; after: ReactNode }) {
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const done = questions.every((it) => answers[it.q.id] !== undefined);
  const right = questions.filter((it) => answers[it.q.id] === it.q.a).length;
  const pct = Math.round((right / questions.length) * 100);
  const saved = useRef(false);

  useEffect(() => {
    if (done && !saved.current) {
      saved.current = true;
      onDone(pct);
    }
  }, [done, pct, onDone]);

  return (
    <section className="quiz stack-lg" aria-label={title}>
      <div className="row-between">
        <h2>{title}</h2>
        <span className="mono small muted">
          {Object.keys(answers).length}/{questions.length}
        </span>
      </div>
      {questions.map((it, n) => {
        const chosen = answers[it.q.id];
        const answered = chosen !== undefined;
        return (
          <div key={it.q.id} className="stack" style={{ gap: "0.5rem" }}>
            <p style={{ fontWeight: 500 }}>
              <span className="mono faint">{n + 1}. </span>
              {it.q.q}
            </p>
            {it.q.o.map((o, i) => (
              <button
                key={o}
                type="button"
                className={`answer${answered && i === it.q.a ? " is-key" : ""}${answered && i === chosen && i !== it.q.a ? " is-miss" : ""}`}
                disabled={answered}
                onClick={() => setAnswers({ ...answers, [it.q.id]: i })}
              >
                <span className="key">{String.fromCharCode(65 + i)}</span>
                {o}
              </button>
            ))}
            {answered && chosen !== it.q.a && it.sec && (
              <p className="small" style={{ color: "var(--red)" }}>
                Nepareizi. Pārlasi:{" "}
                {it.sec.lesson ? (
                  <Link to={`/demo/m/macibas/${it.sec.lesson}`} style={{ textDecoration: "underline" }}>
                    {it.sec.h}
                  </Link>
                ) : (
                  <a href={`#sec-${it.sec.idx}`} style={{ textDecoration: "underline" }}>
                    «{it.sec.h}»
                  </a>
                )}
              </p>
            )}
          </div>
        );
      })}
      {done && (
        <div className="result stack">
          <span className="eyebrow">Rezultāts</span>
          <span className="figure" style={{ color: pct >= PASS ? "var(--accent)" : "var(--amber)" }}>
            {pct}
            <small>%</small>
          </span>
          <p className="small muted">
            {pct >= PASS ? "Ieskaitīts. Rezultāts saglabāts progresā." : `Zem ${PASS}%: tēma nonāk sarakstā "Jāatkārto" sākumlapā. Pārlasi atzīmēto daļu un mēģini vēlreiz.`}
          </p>
          {after}
          {pct < 100 && (
            <button
              type="button"
              className="btn btn-secondary btn-block"
              onClick={() => {
                saved.current = false;
                setAnswers({});
              }}
            >
              Kārtot vēlreiz
            </button>
          )}
        </div>
      )}
    </section>
  );
}

