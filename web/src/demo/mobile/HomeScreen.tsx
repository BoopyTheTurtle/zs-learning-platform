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

      <Topo seed={3} height={40} label={COURSE.map((m) => m.code).join(" · ")} />

      <section className={`status${review.length === 0 && o.avg !== null && o.avg >= PASS ? " ok" : ""}`} aria-label="Statuss">
        <span className="eyebrow">Statuss</span>
        <h1>{review.length > 0 ? `Jāatkārto ${review.length} ${review.length === 1 ? "tēma" : "tēmas"}` : o.read === o.total ? "Viela apgūta" : "Mācības turpinās"}</h1>
        <p className="small muted">
          Izlasītas {o.read} no {o.total} nodarbībām · testu vidējais {o.avg ?? "—"}
          {o.avg !== null && "%"} · scenāriji {o.runs}
        </p>
        {next && (
          <Link to={`/demo/m/macibas/${next.id}`} className="btn btn-primary btn-block" style={{ marginTop: "0.4rem" }}>
            Turpināt: {next.id} {next.title}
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
                  {p.moduleTest && (
                    <>
                      <br />
                      moduļa tests {p.moduleTest.pct}%
                    </>
                  )}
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

      <div className="row wrap">
        <SimBadge>Bezsaiste simulēta</SimBadge>
        <DemoBadge>Vēsture: demo dati</DemoBadge>
      </div>
    </div>
  );
}
