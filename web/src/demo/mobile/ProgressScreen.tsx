import { useState } from "react";
import { Link } from "react-router-dom";
import { readiness, topicStats, useDb, weakTopics } from "../api";
import { MODULES, TOPICS } from "../data/content";
import { Bars, DemoBadge, DraftBadge, LineChart } from "../ui";
import { READINESS_TONE, weekLabels } from "./HomeScreen";
import { AppBar } from "./MobileShell";

const TONE_COLOR = { olive: "var(--olive-light)", sand: "var(--sand)", red: "#e3a29d" };

export default function ProgressScreen() {
  const db = useDb();
  const [range, setRange] = useState<"week" | "month">("week");
  const status = readiness(db.profile, db.attempts);
  const stats = topicStats(db.attempts);
  const weak = new Set(weakTopics(db.attempts).map((w) => w.topic));
  const thisWeek = db.minutesByDay.reduce((a, b) => a + b, 0);
  const checks = db.attempts.filter((a) => a.kind === "check");
  const checkScore = checks.length ? Math.round((checks.filter((a) => a.correct).length / checks.length) * 100) : 0;

  function moduleState(n: number): { label: string; cls: string } {
    const m = MODULES.find((x) => x.number === n);
    if (!m?.available) return { label: "Nav pieejams", cls: "badge-neutral" };
    const topics = TOPICS.filter((t) => t.refs[0].module === n).map((t) => t.id);
    if (topics.some((t) => weak.has(t))) return { label: "Jāatkārto", cls: "badge-warn" };
    if (topics.length && topics.every((t) => stats.some((s) => s.topic === t))) return { label: "Trenēts", cls: "badge-ok" };
    if (topics.some((t) => stats.some((s) => s.topic === t))) return { label: "Iesākts", cls: "badge-neutral" };
    return { label: "Nav sākts", cls: "badge-neutral" };
  }

  return (
    <>
      <AppBar title="Mans progress" />
      <div className="phone-scroll stack-lg">
        <section className="card stack">
          <div className="row-between">
            <span className="eyebrow">Gatavības statuss</span>
            <DraftBadge>Kritēriji: melnraksts</DraftBadge>
          </div>
          <strong style={{ fontSize: "1.5rem", color: TONE_COLOR[READINESS_TONE[status]] }}>{status}</strong>
          <p className="small muted">
            Statusu nosaka noteikumi, nevis AI: zināšanu pārbaudēs vismaz 80% un neviena tēma nav jāatkārto. Scenāriji ir prakse un statusu
            neietekmē. Kritērijus apstiprina instruktors.
          </p>
          <div className="row-between small">
            <span className="muted">Zināšanu pārbaudes</span>
            <strong>{checkScore}%</strong>
          </div>
          <div className="row-between small">
            <span className="muted">Tēmas jāatkārto</span>
            <Link to="/demo/m/temas">
              <strong>{weak.size} →</strong>
            </Link>
          </div>
        </section>

        <section className="card stack">
          <div className="row-between">
            <h2>Mācību vēsture</h2>
            <div className="seg" role="group" aria-label="Periods">
              <button type="button" className={range === "week" ? "on" : ""} aria-pressed={range === "week"} onClick={() => setRange("week")}>
                Nedēļa
              </button>
              <button type="button" className={range === "month" ? "on" : ""} aria-pressed={range === "month"} onClick={() => setRange("month")}>
                Mēnesis
              </button>
            </div>
          </div>
          {range === "week" ? (
            <Bars values={db.minutesByDay} labels={weekLabels()} height={80} highlightLast unit=" min" />
          ) : (
            <Bars values={[14, 9, 18, thisWeek]} labels={["-3 ned.", "-2 ned.", "-1 ned.", "Šī ned."]} height={80} highlightLast unit=" min" />
          )}
          <span className="tiny faint">Minūtes treniņā dienā {range === "week" ? "šonedēļ" : "pa nedēļām"}.</span>
        </section>

        <section className="card stack">
          <div className="row-between">
            <h2>Zināšanu noturība</h2>
            <DemoBadge />
          </div>
          <LineChart points={[60, 64, 70, 66, checkScore || 68]} labels={["Sākums", "1. ned.", "2. ned.", "3. ned.", "Tagad"]} height={180} min={40} max={100} width={340} />
          <span className="tiny faint">Pareizo atbilžu daļa zināšanu pārbaudēs laika gaitā.</span>
        </section>

        <section className="stack">
          <h2>Moduļi</h2>
          <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: "0.4rem" }}>
            {MODULES.map((m) => {
              const s = moduleState(m.number);
              return (
                <li key={m.number} className="card row-between" style={{ padding: "0.7rem 0.9rem", opacity: m.available ? 1 : 0.65 }}>
                  <div className="row grow">
                    <strong style={{ width: 22, color: "var(--faint)" }}>{m.number}</strong>
                    <span className="small grow">{m.available ? m.title : "Nav saņemts, gaida verifikāciju"}</span>
                  </div>
                  <span className={`badge ${s.cls}`}>{s.label}</span>
                </li>
              );
            })}
          </ul>
        </section>
      </div>
    </>
  );
}
