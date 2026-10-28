import { Link, useNavigate } from "react-router-dom";
import { nextTopic, readiness, setOffline, streak, topicOf, topicStats, useDb, weakTopics } from "../api";
import { PHASE_LABEL, SCENARIO } from "../data/content";
import { DEMO_LEARNER_ID } from "../data/seed";
import { Bars, DemoBadge, Icon, Ring, SimBadge } from "../ui";

const DAYS = ["P", "O", "T", "C", "Pk", "S", "Sv"];

export function weekLabels(): string[] {
  const today = (new Date().getDay() + 6) % 7; // Monday = 0
  return Array.from({ length: 7 }, (_, i) => DAYS[(today - 6 + i + 7) % 7]);
}

export const READINESS_TONE = { Gatavs: "olive", Jāatkārto: "sand", "Nav novērtēts": "red" } as const;

export default function HomeScreen() {
  const db = useDb();
  const navigate = useNavigate();
  const status = readiness(db.profile, db.attempts);
  const weak = weakTopics(db.attempts);
  const next = topicOf(nextTopic(db.attempts));
  const minutes = db.minutesByDay.reduce((a, b) => a + b, 0);
  const days = streak(db.minutesByDay);
  const hour = new Date().getHours();
  const hello = hour < 11 ? "Labrīt" : hour < 18 ? "Labdien" : "Labvakar";
  // A topic counts once it has been practised and is not on the R7 weak list.
  const mastered = topicStats(db.attempts).filter((s) => s.errors < 2).length;

  return (
    <div className="phone-scroll stack-lg">
      <div className="row-between" style={{ paddingTop: "0.25rem" }}>
        <div>
          <p className="muted small">{hello},</p>
          <h1 style={{ fontSize: "1.45rem" }}>{DEMO_LEARNER_ID}</h1>
        </div>
        <button
          type="button"
          className="chip"
          onClick={() => setOffline(!db.offline)}
          aria-label={db.offline ? "Bezsaistē. Pieskaries, lai savienotos" : "Sinhronizēts. Pieskaries, lai pārietu bezsaistē"}
        >
          <Icon name={db.offline ? "wifiOff" : "sync"} size={16} stroke={db.offline ? "#d2a85a" : "#a9b796"} />
          <span className="small">{db.offline ? `Bezsaistē${db.pendingSync ? ` · ${db.pendingSync} rindā` : ""}` : "Sinhronizēts"}</span>
        </button>
      </div>

      <section className="card row" aria-label="Treniņa gatavība">
        <Ring
          value={mastered * 10}
          tone={READINESS_TONE[status]}
          label={
            <span>
              <strong style={{ fontSize: "1.25rem" }}>{mastered}</strong>
              <span className="tiny muted">/10</span>
            </span>
          }
        />
        <div className="stack" style={{ gap: "0.3rem" }}>
          <span className="eyebrow">Treniņa gatavība</span>
          <strong style={{ fontSize: "1.2rem" }}>{status}</strong>
          <span className="small muted">
            {weak.length ? `${weak.length} ${weak.length === 1 ? "tēma" : "tēmas"} jāatkārto` : "Visas tēmas kārtībā"} · tēmas apgūtas {mastered}/10
          </span>
          <Link to="/demo/m/progress" className="tiny faint">
            Kā tiek noteikts? →
          </Link>
        </div>
      </section>

      <button type="button" className="btn btn-primary btn-block" style={{ minHeight: 64, fontSize: "1.1rem" }} onClick={() => navigate("/demo/m/trenins")}>
        <Icon name="play" size={20} /> Sākt 5 minūšu treniņu
      </button>

      <section className="stack">
        <h2>Ieteicamais scenārijs</h2>
        <Link to="/demo/m/trenins" className="card card-link stack" style={{ gap: "0.5rem" }}>
          <div className="row wrap">
            <span className="badge badge-neutral">CUF → TFC → TACEVAC</span>
            <span className="badge badge-neutral">
              <Icon name="clock" size={12} /> ~{SCENARIO.minutes} min
            </span>
          </div>
          <strong>{SCENARIO.title}</strong>
          <span className="small muted">{SCENARIO.decisions.length} lēmumi · trenē tēmas, kurās iepriekš bija kļūdas</span>
        </Link>
      </section>

      <section style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
        <div className="card stack" style={{ gap: "0.25rem" }}>
          <span className="row" style={{ color: "var(--sand)" }}>
            <Icon name="flame" size={18} />
          </span>
          <strong style={{ fontSize: "1.4rem" }}>{days} dienas</strong>
          <span className="tiny muted">pēc kārtas</span>
        </div>
        <Link to="/demo/m/temas" className="card card-link stack" style={{ gap: "0.25rem" }}>
          <span className="row" style={{ color: "var(--sand)" }}>
            <Icon name="target" size={18} />
          </span>
          <strong style={{ lineHeight: 1.25 }}>{next.title}</strong>
          <span className="tiny muted">nākamā tēma · {PHASE_LABEL[next.phase]}</span>
        </Link>
      </section>

      <section className="card stack">
        <div className="row-between">
          <h2>Šī nedēļa</h2>
          <span className="small muted">{minutes} min</span>
        </div>
        <Bars values={db.minutesByDay} labels={weekLabels()} height={70} highlightLast unit=" min" />
      </section>

      {weak.length > 0 && (
        <Link to="/demo/m/temas" className="card card-link row-between">
          <div className="stack" style={{ gap: "0.2rem" }}>
            <strong>Tēmas, kuras jāatkārto</strong>
            <span className="small muted">{weak.map((w) => topicOf(w.topic).title).join(", ")}</span>
          </div>
          <Icon name="arrow" size={18} />
        </Link>
      )}

      <div className="row wrap tiny faint">
        <SimBadge>Bezsaiste simulēta</SimBadge>
        <DemoBadge>Vēsture: demo dati</DemoBadge>
      </div>
    </div>
  );
}
