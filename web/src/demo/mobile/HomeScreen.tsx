import { Link } from "react-router-dom";
import { setOffline, streak, useDb } from "../api";
import { COURSE, lessonById, SCENARIOS } from "../data/course";
import { DEMO_LEARNER_ID } from "../data/seed";
import { moduleProgress, nextLesson, overall, PASS, toReview, useLearn } from "../learn";
import { Bars, DemoBadge, Icon, SimBadge, Topo } from "../ui";

const DAYS = ["P", "O", "T", "C", "Pk", "S", "Sv"];

export function weekLabels(): string[] {
  const today = (new Date().getDay() + 6) % 7; // Monday = 0
  return Array.from({ length: 7 }, (_, i) => DAYS[(today - 6 + i + 7) % 7]);
}

/**
 * Home is also the progress page. Order: what to do next, where you stand,
 * what to revise (each one tap away), then the week.
 */
export default function HomeScreen() {
  const db = useDb();
  const s = useLearn();
  const o = overall(s);
  const next = nextLesson(s);
  const review = toReview(s);
  const scenario = SCENARIOS[0];
  const lastRun = s.runs[s.runs.length - 1];
  const minutes = db.minutesByDay.reduce((a, b) => a + b, 0);
  const days = streak(db.minutesByDay);
  const hour = new Date().getHours();
  const hello = hour < 11 ? "Labrīt" : hour < 18 ? "Labdien" : "Labvakar";

  return (
    <div className="phone-scroll stack-lg">
      <div className="row-between">
        <div>
          <p className="eyebrow">{hello}</p>
          <h1 className="mono" style={{ fontSize: "1.35rem", fontWeight: 400 }}>
            {DEMO_LEARNER_ID}
          </h1>
        </div>
        <button
          type="button"
          className="chip"
          onClick={() => setOffline(!db.offline)}
          aria-label={db.offline ? "Bezsaistē. Pieskaries, lai savienotos" : "Sinhronizēts. Pieskaries, lai pārietu bezsaistē"}
        >
          <Icon name={db.offline ? "wifiOff" : "sync"} size={14} stroke={db.offline ? "var(--amber)" : "var(--accent)"} />
          {db.offline ? "Bezsaistē" : "Sinhronizēts"}
        </button>
      </div>

      <section className="stack" aria-label="Turpini" style={{ gap: "0.9rem" }}>
        <Topo seed={3} height={56} label={COURSE.map((m) => m.code).join(" · ")} />
        {next ? (
          <>
            <div className="stack" style={{ gap: "0.3rem" }}>
              <span className="eyebrow">
                Turpini mācības · {next.module.n}. modulis · ~{next.min} min
              </span>
              <h2 style={{ fontSize: "1.4rem" }}>
                {next.id} {next.title}
              </h2>
            </div>
            <Link to={`/demo/m/macibas/${next.id}`} className="btn btn-primary btn-block">
              {s.read[next.id] ? "Pildīt testu" : "Lasīt un pildīt testu"}
              <span className="arrow-box">
                <Icon name="arrow" size={14} />
              </span>
            </Link>
          </>
        ) : (
          <h2>Visas nodarbības izietas. Pārbaudi sevi scenārijā.</h2>
        )}
        <Link to={`/demo/m/scenariji/${scenario.id}`} className="list-link">
          <span className="eyebrow">Scenārijs</span>
          <span className="grow">{scenario.title}</span>
          <span className="tiny faint">{lastRun ? `${lastRun.pct}%` : `${scenario.levels.length} līmeņi`}</span>
          <Icon name="arrow" size={16} />
        </Link>
      </section>

      <section className="stack" style={{ gap: "0.6rem" }} aria-label="Progress">
        <h2>Progress</h2>
        <div className="stat-row">
          <div>
            <span className="eyebrow">Viela</span>
            <span className="figure">
              {o.pct}
              <small>%</small>
            </span>
          </div>
          <div>
            <span className="eyebrow">Testi</span>
            <span className="figure">
              {o.avg ?? "—"}
              {o.avg !== null && <small>%</small>}
            </span>
          </div>
          <div>
            <span className="eyebrow">Sērija</span>
            <span className="figure">
              {days}
              <small>d.</small>
            </span>
          </div>
        </div>
        <div className="list-rows">
          {COURSE.map((m) => {
            const p = moduleProgress(m, s);
            return (
              <Link key={m.n} to="/demo/m/macibas" className="modrow">
                <span className="mono faint">{m.n}</span>
                <span className="grow stack" style={{ gap: "0.35rem" }}>
                  <span>{m.title}</span>
                  <span className="bar">
                    <span style={{ width: `${(p.read / p.total) * 100}%` }} />
                  </span>
                </span>
                <span className="tiny faint" style={{ textAlign: "right" }}>
                  {p.read}/{p.total} izlasītas
                  <br />
                  tests {p.avg === null ? "—" : `${p.avg}%`}
                </span>
              </Link>
            );
          })}
        </div>
      </section>

      <section className="stack" style={{ gap: "0.6rem" }} aria-label="Jāatkārto">
        <div className="row-between">
          <h2>Jāatkārto</h2>
          <span className="tiny faint">tests zem {PASS}% vai izlaists scenārijā</span>
        </div>
        {review.length === 0 ? (
          <p className="small muted">Šobrīd nekas. Labs darbs.</p>
        ) : (
          <div className="list-rows">
            {review.map((r) => {
              const l = lessonById(r.lessonId);
              return (
                <Link key={r.lessonId} to={`/demo/m/macibas/${r.lessonId}`}>
                  <span className="mono faint">{r.lessonId}</span>
                  <span className="grow">{l?.title}</span>
                  <span className="tiny" style={{ color: "var(--amber)" }}>
                    {r.why}
                  </span>
                  <Icon name="arrow" size={16} />
                </Link>
              );
            })}
          </div>
        )}
      </section>

      <section className="stack" style={{ gap: "0.5rem" }}>
        <div className="row-between">
          <h2>Šī nedēļa</h2>
          <span className="figure" style={{ fontSize: "1rem" }}>
            {minutes}
            <small>min</small>
          </span>
        </div>
        <Bars values={db.minutesByDay} labels={weekLabels()} height={64} highlightLast unit=" min" />
      </section>

      <div className="row wrap">
        <SimBadge>Bezsaiste simulēta</SimBadge>
        <DemoBadge>Vēsture: demo dati</DemoBadge>
      </div>
    </div>
  );
}
