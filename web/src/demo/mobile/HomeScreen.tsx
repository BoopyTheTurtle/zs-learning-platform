import { Link } from "react-router-dom";
import { setOffline, useDb } from "../api";
import { SCENARIOS } from "../data/course";
import { useCourse } from "../courseStore";
import { DEMO_LEARNER_ID } from "../data/seed";
import { moduleProgress, nextStep, overall, PASS, toReview, useLearn } from "../learn";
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
  const { course: COURSE, lessonById } = useCourse();
  const o = overall(s);
  const next = nextStep(s);
  const review = toReview(s);
  const minutes = db.minutesByDay.reduce((a, b) => a + b, 0);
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

      <Topo seed={3} height={40} label={`${COURSE.map((m) => `${m.n}.`).join(", ")} modulis`} />

      {/* One block: where you stand, what to revise (each a direct link), and the next step. Nothing repeats below. */}
      <section className={`status${review.length ? " warn" : ""}`} aria-label="Statuss">
        <span className="eyebrow">Statuss</span>
        <h1>{review.length > 0 ? `Jāatkārto ${review.length} ${review.length === 1 ? "tēma" : "tēmas"}` : o.read === o.total ? "Viela apgūta" : "Mācības turpinās"}</h1>
        <p className="small muted">
          Izlasītas {o.read} no {o.total} nodarbībām · moduļu testi {o.tested}/{o.modules} · scenāriji {o.runs}
        </p>
        {review.length > 0 && (
          <div className="review-list">
            {review.map((r) => (
              <Link key={r.lessonId} to={`/demo/m/macibas/${r.lessonId}`}>
                <span className="grow">
                  {lessonById(r.lessonId)?.title}
                  <small>{r.why}</small>
                </span>
                <Icon name="arrow" size={16} />
              </Link>
            ))}
          </div>
        )}
        {next && (
          <Link to={next.to} className="btn btn-primary btn-block" style={{ marginTop: "0.4rem" }}>
            Turpināt: {next.label}
            <span className="arrow-box">
              <Icon name="arrow" size={14} />
            </span>
          </Link>
        )}
      </section>

      <section className="stack" style={{ gap: "0.6rem" }} aria-label="Progress pa moduļiem">
        <h2>Progress pa moduļiem</h2>
        <div className="stat-row">
          <div>
            <span className="eyebrow">Viela</span>
            <span className="figure">
              {o.pct}
              <small>%</small>
            </span>
          </div>
          <div>
            <span className="eyebrow">Moduļu testi</span>
            <span className="figure">
              {o.avg ?? "—"}
              {o.avg !== null && <small>%</small>}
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
                  tests {p.test ? `${p.test.pct}%` : "—"}
                </span>
              </Link>
            );
          })}
        </div>
        <Link to="/demo/m/progress" className="list-link">
          <span className="grow">Atbildes un kļūdas</span>
          <Icon name="arrow" size={16} />
        </Link>
      </section>


      <section className="stack" style={{ gap: "0.6rem" }} aria-label="Scenāriji">
        <h2>Scenāriji</h2>
        <div className="list-rows">
          {SCENARIOS.map((sc) => {
            const runs = s.runs.filter((r) => r.scenario === sc.id);
            const last = runs[runs.length - 1];
            return (
              <Link key={sc.id} to={`/demo/m/scenariji/${sc.id}`}>
                <span className="grow">{sc.title}</span>
                <span className="tiny" style={{ color: last ? (last.pct >= PASS ? "var(--accent)" : "var(--amber)") : "var(--faint)" }}>
                  {last ? `${last.pct}%` : "nav izieta"}
                </span>
                <Icon name="arrow" size={16} />
              </Link>
            );
          })}
        </div>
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

      <Link to="/demo/m/profils" className="list-link">
        <span className="grow">
          Profils un privātums
          <small className="block muted">Kas redz tavus datus</small>
        </span>
        <Icon name="arrow" size={16} />
      </Link>

      <div className="row wrap">
        <SimBadge>Bezsaiste simulēta</SimBadge>
        <DemoBadge>Vēsture: demo dati</DemoBadge>
      </div>
    </div>
  );
}
