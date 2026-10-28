import { useState } from "react";
import { PILOT, TOPIC_ERRORS } from "../data/seed";
import { topicOf } from "../api";
import { Bars, DemoBadge, Icon, LineChart, Meter } from "../ui";
import { DeskHead, DeskShell, Kpi } from "./DeskShell";

/**
 * Pilot evaluation for decision-makers. Demo figures and real measurements never mix: the
 * "measured" view stays empty until a pilot runs.
 */
export default function PilotPage() {
  const [source, setSource] = useState<"demo" | "real">("demo");
  return (
    <DeskShell
      role="Pilota novērtējums"
      who="Aizsardzības ministrija · skatītājs (demo)"
      active="pilots"
      onNav={() => undefined}
      nav={[{ id: "pilots", label: "Efektivitātes rādītāji", icon: "chart" }]}
    >
      <DeskHead
        title="Pilota efektivitātes rādītāji"
        sub="Vai īsi digitāli treniņi uztur TCCC/CLS zināšanas starp kursiem?"
        right={
          <div className="seg" role="group" aria-label="Datu avots">
            <button type="button" className={source === "demo" ? "on" : ""} aria-pressed={source === "demo"} onClick={() => setSource("demo")}>
              Demo dati
            </button>
            <button type="button" className={source === "real" ? "on" : ""} aria-pressed={source === "real"} onClick={() => setSource("real")}>
              Faktiskie mērījumi
            </button>
          </div>
        }
      />

      <div className="card row" style={{ marginBottom: "1rem", borderColor: "#5b4d2d" }}>
        <span style={{ color: "var(--amber)" }}>
          <Icon name="info" />
        </span>
        <p className="small">
          Digitālās zināšanu pārbaudes nepierāda praktisku medicīnisko kompetenci. Tās papildina, nevis aizstāj, praktiskās nodarbības un instruktora
          vērtējumu.
        </p>
      </div>

      {source === "real" ? <NoData /> : <DemoMetrics />}
    </DeskShell>
  );
}

function NoData() {
  return (
    <section className="card stack" style={{ maxWidth: 620 }}>
      <h2>Faktisko mērījumu vēl nav</h2>
      <p className="muted small">
        Pilots vēl nav sācies. Šeit parādīsies tikai reāli mērījumi no pilota grupas pēc datu aizsardzības novērtējuma. Demo skaitļi šajā skatā
        netiek rādīti.
      </p>
      <ul className="small muted" style={{ margin: 0, paddingLeft: "1.1rem" }}>
        <li>Brīvprātīga dalība un atgriešanās: no lietošanas notikumiem (xAPI)</li>
        <li>Zināšanas pirms un pēc: tie paši apstiprinātie jautājumi abos mērījumos</li>
        <li>Noturība: atkārtota pārbaude pēc 2, 4 un 8 nedēļām</li>
      </ul>
    </section>
  );
}

function DemoMetrics() {
  const participation = Math.round((PILOT.participating / PILOT.invited) * 100);
  const lastReturn = PILOT.weeklyReturn[PILOT.weeklyReturn.length - 1];
  return (
    <>
      <div className="row" style={{ marginBottom: "0.75rem" }}>
        <DemoBadge>DEMO dati: izdomāti skaitļi, nav mērījumu</DemoBadge>
      </div>
      <div className="kpis" style={{ marginBottom: "1rem" }}>
        <Kpi label="Brīvprātīga dalība" value={`${participation}%`} note={`${PILOT.participating} no ${PILOT.invited} uzaicinātajiem`} />
        <Kpi label="Atgriežas katru nedēļu" value={`${lastReturn}%`} note="5. nedēļā" />
        <Kpi label="Scenāriju pabeigšana" value={`${PILOT.scenarioCompletion}%`} />
        <Kpi label="Zināšanas pirms → pēc" value={`${PILOT.pre}% → ${PILOT.post}%`} tone="ok" note="tie paši jautājumi" />
      </div>

      <div className="grid-2" style={{ marginBottom: "1rem" }}>
        <section className="card stack">
          <h2>Zināšanu noturība laika gaitā</h2>
          <LineChart points={PILOT.retention.map((r) => r.score)} labels={PILOT.retention.map((r) => `${r.weeks} ned.`)} min={40} max={100} height={200} />
          <span className="tiny faint">Pareizo atbilžu daļa atkārtotā pārbaudē pēc treniņa. Sākuma līmenis: {PILOT.pre}%.</span>
        </section>
        <section className="card stack">
          <h2>Iknedēļas atgriešanās</h2>
          <Bars values={PILOT.weeklyReturn.slice(1)} labels={["1.", "2.", "3.", "4.", "5."]} height={150} max={100} unit="%" showValues />
          <span className="tiny faint">Dalībnieku daļa, kas trenējās attiecīgajā pilota nedēļā.</span>
        </section>
      </div>

      <div className="grid-2">
        <section className="card stack">
          <h2>Atkārtotas kļūdas pa tēmām</h2>
          {TOPIC_ERRORS.slice(0, 5).map((t) => (
            <div key={t.topic} className="stack" style={{ gap: "0.3rem" }}>
              <div className="row-between small">
                <span>{topicOf(t.topic).title}</span>
                <span className="muted">{t.rate}%</span>
              </div>
              <Meter value={t.rate} crit={t.rate >= 35} />
            </div>
          ))}
        </section>
        <section className="card stack">
          <h2>Instruktoru pārskatīšanas slodze</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Nedēļa</th>
                  <th>Melnraksti</th>
                  <th>Mediāna, min</th>
                </tr>
              </thead>
              <tbody>
                {PILOT.reviewLoad.map((r) => (
                  <tr key={r.week}>
                    <td>{r.week}</td>
                    <td>{r.items}</td>
                    <td>{r.minutes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <span className="tiny faint">Cik AI melnrakstu un kursantu jautājumu instruktori pārskatīja un cik ilgi tas aizņēma.</span>
        </section>
      </div>
    </>
  );
}
