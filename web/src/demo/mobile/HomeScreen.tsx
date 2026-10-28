import { Link, useNavigate } from "react-router-dom";
import { nextTopic, readiness, setOffline, streak, topicOf, topicStats, useDb, weakTopics } from "../api";
import { SCENARIO } from "../data/content";
import { DEMO_LEARNER_ID } from "../data/seed";
import { Bars, DemoBadge, Icon, SimBadge, Topo } from "../ui";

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

  // Order: one main action first, then where you stand, then what to fix (each one tap away), then the week.
  return (
    <div className="phone-scroll stack-lg">
      <div className="row-between">
        <div>
          <p className="eyebrow">{hello}</p>
          <h1 className="mono" style={{ fontSize: "1.35rem", fontWeight: 400 }}>{DEMO_LEARNER_ID}</h1>
        </div>
        <button
          type="button"
          className="chip"
          onClick={() => setOffline(!db.offline)}
          aria-label={db.offline ? "Bezsaistē. Pieskaries, lai savienotos" : "Sinhronizēts. Pieskaries, lai pārietu bezsaistē"}
        >
          <Icon name={db.offline ? "wifiOff" : "sync"} size={14} stroke={db.offline ? "var(--amber)" : "var(--accent)"} />
          {db.offline ? `Bezsaistē${db.pendingSync ? ` · ${db.pendingSync}` : ""}` : "Sinhronizēts"}
        </button>
      </div>

      <section className="stack" aria-label="Nākamais treniņš" style={{ gap: "0.9rem" }}>
        <Topo seed={3} height={64} label="CUF → TFC → TACEVAC" />
        <div className="stack" style={{ gap: "0.35rem" }}>
          <span className="eyebrow">Nākamais treniņš · ~{SCENARIO.minutes} min</span>
          <h2 style={{ fontSize: "1.45rem" }}>{SCENARIO.title}</h2>
          <p className="small muted">{SCENARIO.decisions.length} lēmumi · trenē tēmas, kurās iepriekš bija kļūdas</p>
        </div>
        <button type="button" className="btn btn-primary btn-block" onClick={() => navigate("/demo/m/trenins")}>
          Sākt treniņu
          <span className="arrow-box"><Icon name="arrow" size={14} /></span>
        </button>
      </section>

      <section className="stat-row" aria-label="Treniņa gatavība">
        <Link to="/demo/m/progress">
          <span className="eyebrow">Gatavība</span>
          <span style={{ color: status === "Gatavs" ? "var(--accent)" : "var(--amber)" }}>{status}</span>
        </Link>
        <div>
          <span className="eyebrow">Apgūtas</span>
          <span className="figure">{mastered}<small>/10</small></span>
        </div>
        <div>
          <span className="eyebrow">Sērija</span>
          <span className="figure">{days}<small>d.</small></span>
        </div>
      </section>

      {weak.length > 0 && (
        <section className="stack" style={{ gap: "0.5rem" }}>
          <div className="row-between">
            <h2>Jāatkārto</h2>
            <Link to="/demo/m/temas" className="tiny faint">Visas →</Link>
          </div>
          <div className="list-rows">
            {weak.map((w) => (
              <Link key={w.topic} to={`/demo/m/trenins?tema=${w.topic}`}>
                <span className="grow">{topicOf(w.topic).title}</span>
                <span className="tiny faint">Trenēt ~2 min</span>
                <Icon name="arrow" size={16} />
              </Link>
            ))}
          </div>
        </section>
      )}

      <section className="stack" style={{ gap: "0.5rem" }}>
        <div className="row-between">
          <h2>Šī nedēļa</h2>
          <span className="figure" style={{ fontSize: "1rem" }}>{minutes}<small>min</small></span>
        </div>
        <span className="tiny faint">Nākamā jaunā tēma: {next.title}</span>
        <Bars values={db.minutesByDay} labels={weekLabels()} height={64} highlightLast unit=" min" />
      </section>

      <div className="row wrap">
        <SimBadge>Bezsaiste simulēta</SimBadge>
        <DemoBadge>Vēsture: demo dati</DemoBadge>
      </div>
    </div>
  );
}
