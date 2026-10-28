import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import type { Question } from "../data/course";
import { useCourse } from "../courseStore";
import { markRead, moduleProgress, PASS, saveModuleTest, useLearn, type AnswerLog } from "../learn";
import { DraftBadge, Icon } from "../ui";
import { AppBar } from "./MobileShell";

/** Course page: modules with a reading progress bar, their lessons, and a test at the end. */
export default function LearnScreen() {
  const s = useLearn();
  const { course: COURSE } = useCourse();
  return (
    <>
      <AppBar title="Mācības" />
      <div className="phone-scroll stack-lg">
        <p className="small muted">Izlasi moduļa nodarbības pēc kārtas. Moduļa beigās ir tests par visu moduli.</p>
        {COURSE.map((m) => {
          const p = moduleProgress(m, s);
          const qCount = m.lessons.reduce((a, l) => a + l.qs.length, 0);
          return (
            <section key={m.n} className="module" aria-label={`${m.n}. modulis`}>
              <header>
                <span className="eyebrow">
                  {m.n}. modulis
                </span>
                <h2>{m.title}</h2>
                <div className="readbar" aria-label={`Izlasītas ${p.read} no ${p.total} nodarbībām`}>
                  <span className="bar">
                    <span style={{ width: `${(p.read / p.total) * 100}%` }} />
                  </span>
                  <span className="small muted">
                    Izlasīts {p.read}/{p.total}
                  </span>
                </div>
              </header>
              <ol className="lessons">
                {m.lessons.map((l) => (
                  <li key={l.id}>
                    <Link to={`/demo/m/macibas/${l.id}`} className={s.read[l.id] ? "is-read" : ""}>
                      <span className="mono faint">{l.id}</span>
                      <span className="grow">{l.title}</span>
                      <span className="small faint">{s.read[l.id] ? "izlasīts" : `~${l.min} min`}</span>
                    </Link>
                  </li>
                ))}
                <li>
                  <Link to={`/demo/m/macibas/modulis/${m.n}`} className="test-row">
                    <span className="mono faint">T</span>
                    <span className="grow">Moduļa tests · {qCount} jautājumi</span>
                    <span className="small" style={{ color: p.test ? (p.test.pct >= PASS ? "var(--accent)" : "var(--amber)") : "var(--faint)" }}>
                      {p.test ? `${p.test.pct}%` : "nav kārtots"}
                    </span>
                  </Link>
                </li>
              </ol>
            </section>
          );
        })}
      </div>
    </>
  );
}

/** One lesson to read. Reaching the end marks it read; the last lesson of a module leads to the module test. */
export function LessonScreen() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { lessonById } = useCourse();
  const lesson = lessonById(id);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = endRef.current;
    if (!el || !lesson) return;
    const io = new IntersectionObserver((e) => e[0].isIntersecting && markRead(lesson.id), { threshold: 0.5 });
    io.observe(el);
    return () => io.disconnect();
  }, [lesson]);

  if (!lesson) return <AppBar title="Nodarbība nav atrasta" back="/demo/m/macibas" />;
  const m = lesson.module;
  const idx = m.lessons.findIndex((l) => l.id === lesson.id);
  const next = m.lessons[idx + 1];

  return (
    <>
      <AppBar title={`${lesson.id} ${lesson.title}`} back="/demo/m/macibas" />
      <div className="phone-scroll stack-lg">
        <div className="stack" style={{ gap: "0.4rem" }}>
          <span className="eyebrow">
            {m.n}. modulis · nodarbība {idx + 1} no {m.lessons.length} · ~{lesson.min} min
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
              Avots: {sec.slide.includes("modulis") ? sec.slide : `${m.n}. modulis «${m.title}», ${sec.slide}`}
            </span>
          </section>
        ))}
        <DraftBadge>Saturs: melnraksts, gaida instruktora apstiprinājumu</DraftBadge>

        <div ref={endRef} className="stack">
          {next ? (
            <button type="button" className="btn btn-primary btn-block" onClick={() => navigate(`/demo/m/macibas/${next.id}`)}>
              Nākamā: {next.id} {next.title}
              <span className="arrow-box">
                <Icon name="arrow" size={14} />
              </span>
            </button>
          ) : (
            <Link to={`/demo/m/macibas/modulis/${m.n}`} className="btn btn-primary btn-block">
              Kārtot {m.n}. moduļa testu
              <span className="arrow-box">
                <Icon name="arrow" size={14} />
              </span>
            </Link>
          )}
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

/** The module test: every question of the module's lessons. Wrong answers name the lesson to reread. */
export function ModuleTestScreen() {
  const { n = "" } = useParams();
  const { course } = useCourse();
  const m = course.find((x) => String(x.n) === n);
  if (!m) return <AppBar title="Modulis nav atrasts" back="/demo/m/macibas" />;
  return (
    <>
      <AppBar title={`${m.n}. moduļa tests`} back="/demo/m/macibas" />
      <div className="phone-scroll stack-lg">
        <p className="small muted">{m.title}. Pēc katras atbildes redzi, vai tā ir pareiza un kur to pārlasīt.</p>
        <Quiz
          questions={m.lessons.flatMap((l) => l.qs.map((q) => ({ q, lesson: l.id, where: `${l.id} ${l.title}` })))}
          onDone={(pct, weak, answers) => saveModuleTest(m.n, pct, weak, answers)}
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
  lesson: string;
  where: string;
}

/** Questions one after another; one tap answers and shows right or wrong at once. */
function Quiz({ questions, onDone, after }: { questions: QuizItem[]; onDone: (pct: number, weak: string[], answers: AnswerLog[]) => void; after: ReactNode }) {
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const done = questions.every((it) => answers[it.q.id] !== undefined);
  const wrong = questions.filter((it) => answers[it.q.id] !== undefined && answers[it.q.id] !== it.q.a);
  const weak = [...new Set(wrong.map((w) => w.lesson))];
  const pct = Math.round(((questions.length - wrong.length) / questions.length) * 100);
  const saved = useRef(false);

  useEffect(() => {
    if (done && !saved.current) {
      saved.current = true;
      onDone(
        pct,
        weak,
        questions.map((it) => ({ q: it.q.q, chosen: it.q.o[answers[it.q.id]], right: it.q.o[it.q.a], ok: answers[it.q.id] === it.q.a, lesson: it.lesson })),
      );
    }
  }, [done, pct, weak, onDone, questions, answers]);

  return (
    <section className="quiz stack-lg" aria-label="Tests">
      <div className="row-between">
        <h2>{questions.length} jautājumi</h2>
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
            {answered && chosen !== it.q.a && (
              <p className="small" style={{ color: "var(--red)" }}>
                Nepareizi. Pārlasi:{" "}
                <Link to={`/demo/m/macibas/${it.lesson}`} style={{ textDecoration: "underline" }}>
                  {it.where}
                </Link>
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
            {weak.length === 0 ? "Visas atbildes pareizas. Rezultāts saglabāts progresā." : `Nodarbības ar kļūdām (${weak.join(", ")}) ir sarakstā "Jāatkārto" sākumlapā.`}
          </p>
          {after}
          {pct < 100 && (
            <button
              type="button"
              className="btn btn-secondary btn-block"
              onClick={() => {
                saved.current = false;
                setAnswers({});
                window.scrollTo(0, 0);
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
