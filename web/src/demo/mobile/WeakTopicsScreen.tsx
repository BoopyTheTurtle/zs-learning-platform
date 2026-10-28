import { Link } from "react-router-dom";
import { topicOf, topicStats, useDb, weakTopics } from "../api";
import { PHASE_LABEL, refShort } from "../data/content";
import { Icon, Meter } from "../ui";
import { AppBar } from "./MobileShell";

/** Weak topics after rule R7 (missed twice or more), with one-tap practice. A suggestion only. */
export default function WeakTopicsScreen() {
  const { attempts } = useDb();
  const weak = weakTopics(attempts);
  const others = topicStats(attempts)
    .filter((s) => s.errors < 2)
    .sort((a, b) => b.errors - a.errors);

  return (
    <>
      <AppBar title="Tēmas, kuras jāatkārto" back="/demo/m" />
      <div className="phone-scroll stack-lg">
        <p className="small muted">
          Tēma nonāk šeit, ja tajā kļūdījies vismaz divas reizes. Tas ir tikai ieteikums tev; neviens netiek sodīts par kļūdām treniņā.
        </p>

        {weak.length === 0 && <div className="card">Šobrīd nav tēmu, kuras jāatkārto. Labs darbs.</div>}

        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {weak.map((s, i) => {
            const t = topicOf(s.topic);
            const rate = Math.round((s.errors / s.attempts) * 100);
            return (
              <li key={s.topic} className="card stack" style={{ gap: "0.6rem" }}>
                <div className="row-between">
                  <span className="eyebrow">{i === 0 ? "Svarīgākā" : PHASE_LABEL[t.phase]}</span>
                  <span className="tiny muted">{refShort(t.refs[0])}</span>
                </div>
                <strong style={{ fontSize: "1.08rem" }}>{t.title}</strong>
                <div className="stack" style={{ gap: "0.3rem" }}>
                  <div className="row-between small">
                    <span className="muted">Kļūdas</span>
                    <span>
                      {s.errors} no {s.attempts} ({rate}%)
                    </span>
                  </div>
                  <Meter value={rate} crit={rate >= 50} label={`${t.title}: kļūdu biežums ${rate}%`} />
                </div>
                <span className="small muted">Ieteikums: īss treniņš par šo tēmu, ~2 min.</span>
                <Link to={`/demo/m/trenins?tema=${s.topic}`} className="btn btn-primary btn-sm" style={{ justifySelf: "start" }}>
                  <Icon name="play" size={16} /> Trenēt tagad
                </Link>
              </li>
            );
          })}
        </ul>

        {others.length > 0 && (
          <section className="stack">
            <h2>Citas trenētās tēmas</h2>
            {others.map((s) => (
              <div key={s.topic} className="row-between small" style={{ padding: "0.4rem 0" }}>
                <span>{topicOf(s.topic).title}</span>
                <span className="muted">
                  {s.errors} kļūda{s.errors === 1 ? "" : "s"} no {s.attempts}
                </span>
              </div>
            ))}
          </section>
        )}
      </div>
    </>
  );
}
