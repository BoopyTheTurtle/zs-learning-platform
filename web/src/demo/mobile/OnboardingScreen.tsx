import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { recordAttempt, saveProfile } from "../api";
import { BASELINE, ROLES, UNITS, refShort } from "../data/content";
import { Icon, SimBadge } from "../ui";

const LAST_CLS = ["Pēdējo 3 mēnešu laikā", "Pirms 3–6 mēnešiem", "Pirms 6–12 mēnešiem", "Vairāk nekā pirms gada", "Neesmu apmeklējis"];

/**
 * Onboarding in under two minutes: who you are, when you last trained, five baseline questions.
 * The baseline shows no right or wrong per question; it only sets the starting level.
 */
export default function OnboardingScreen() {
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [nickname, setNickname] = useState("");
  const [unit, setUnit] = useState(UNITS[0]);
  const [role, setRole] = useState(ROLES[0]);
  const [lastCls, setLastCls] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  const total = 3 + BASELINE.length;
  const qIndex = step - 3;
  const question = BASELINE[qIndex];
  const correct = BASELINE.filter((q) => answers[q.id] === q.sourceKey).length;

  async function finish() {
    setSaving(true);
    for (const q of BASELINE) {
      recordAttempt({ decisionId: q.id, topic: q.topic, chosen: answers[q.id], correct: answers[q.id] === q.sourceKey, at: new Date().toISOString(), kind: "check" }, 0);
    }
    await saveProfile({ nickname: nickname.trim() || "Zemessargs", unit, role, lastCls, baseline: { correct, total: BASELINE.length } });
    navigate("/demo/m", { replace: true });
  }

  return (
    <>
      <header className="app-bar">
        {step > 0 && step <= total ? (
          <button type="button" className="icon-btn" aria-label="Atpakaļ" onClick={() => setStep(step - 1)}>
            <Icon name="back" />
          </button>
        ) : (
          <span style={{ width: 44 }} />
        )}
        <div className="grow progress-steps" aria-label={`Solis ${Math.min(step + 1, total + 1)} no ${total + 1}`}>
          {Array.from({ length: total + 1 }, (_, i) => (
            <i key={i} className={i < step ? "done" : i === step ? "now" : ""} />
          ))}
        </div>
        <span style={{ width: 44 }} />
      </header>

      <div className="phone-scroll stack-lg">
        {step === 0 && (
          <>
            <div className="stack" style={{ paddingTop: "1.5rem" }}>
              <span style={{ color: "var(--sand)" }}>
                <Icon name="shield" size={44} />
              </span>
              <span className="eyebrow">TCCC / CLS atkārtošana</span>
              <h1>Uzturi zināšanas, kas glābj dzīvību</h1>
              <p className="muted">Treniņš aizņem 3–5 minūtes. Tu redzi, ko atceries labi un kas jāatkārto. Kļūdas šeit ir daļa no mācīšanās.</p>
            </div>
            <label className="stack small">
              Kā tevi uzrunāt? (nav obligāti)
              <input value={nickname} onChange={(e) => setNickname(e.target.value)} placeholder="Piemēram, Mārtiņš" autoComplete="off" />
              <span className="faint tiny">Vārds paliek tikai šajā ierīcē. Platformā tu esi pseidonīms.</span>
            </label>
          </>
        )}

        {step === 1 && (
          <div className="stack-lg">
            <div className="stack">
              <span className="eyebrow">Par tevi</span>
              <h1>Vienība un loma</h1>
              <p className="muted small">Vajadzīgs, lai ieteiktu piemērotus scenārijus.</p>
            </div>
            <label className="stack small">
              Vienība
              <select value={unit} onChange={(e) => setUnit(e.target.value)}>
                {UNITS.map((u) => (
                  <option key={u}>{u}</option>
                ))}
              </select>
            </label>
            <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
              <legend className="small" style={{ marginBottom: "0.5rem" }}>
                Loma
              </legend>
              {ROLES.map((r) => (
                <button key={r} type="button" className={`answer${role === r ? " selected" : ""}`} aria-pressed={role === r} onClick={() => setRole(r)}>
                  {r}
                </button>
              ))}
            </fieldset>
            <span className="tiny faint row">
              <SimBadge>Demo</SimBadge> Īstajā sistēmā vienību un lomu saņem no personāla sistēmas.
            </span>
          </div>
        )}

        {step === 2 && (
          <div className="stack-lg">
            <div className="stack">
              <span className="eyebrow">Pēdējā apmācība</span>
              <h1>Kad pēdējo reizi apguvi CLS kursu?</h1>
            </div>
            <div className="stack">
              {LAST_CLS.map((o) => (
                <button key={o} type="button" className={`answer${lastCls === o ? " selected" : ""}`} aria-pressed={lastCls === o} onClick={() => setLastCls(o)}>
                  {o}
                </button>
              ))}
            </div>
          </div>
        )}

        {question && (
          <div className="stack-lg">
            <div className="stack">
              <span className="eyebrow">
                Sākuma pārbaude · {qIndex + 1} no {BASELINE.length}
              </span>
              <h1 style={{ fontSize: "1.35rem" }}>{question.question}</h1>
              <span className="tiny faint">Avots: {refShort(question.ref)}</span>
            </div>
            <div className="stack">
              {question.options.map((o, i) => (
                <button
                  key={o.id}
                  type="button"
                  className={`answer${answers[question.id] === o.id ? " selected" : ""}`}
                  aria-pressed={answers[question.id] === o.id}
                  onClick={() => setAnswers({ ...answers, [question.id]: o.id })}
                >
                  <span className="key">{String.fromCharCode(65 + i)}</span>
                  {o.text}
                </button>
              ))}
            </div>
            <p className="tiny faint">Šeit pareizās atbildes netiek rādītas. Rezultāts nosaka tikai sākuma līmeni.</p>
          </div>
        )}

        {step === total && (
          <div className="stack-lg" style={{ paddingTop: "1rem" }}>
            <span style={{ color: "var(--olive-light)" }}>
              <Icon name="check" size={44} />
            </span>
            <h1>Sākuma līmenis noteikts</h1>
            <div className="card row-between">
              <span className="muted">Sākuma pārbaude</span>
              <strong style={{ fontSize: "1.4rem" }}>
                {correct} / {BASELINE.length}
              </strong>
            </div>
            <p className="muted">
              Pēc tava rezultāta izveidosim treniņu plānu. Pirmais ieteikums: {correct >= 4 ? "scenārijs par MARCH PAWS secību" : "atkārtot rīcību ugunsdarbības zonā"}.
            </p>
          </div>
        )}
      </div>

      <div style={{ padding: "0.75rem 1rem 1rem", borderTop: "1px solid var(--line)" }}>
        {step < total ? (
          <button
            type="button"
            className="btn btn-primary btn-block"
            disabled={(step === 2 && !lastCls) || (!!question && !answers[question.id])}
            onClick={() => setStep(step + 1)}
          >
            {step === 0 ? "Sākt" : "Turpināt"}
          </button>
        ) : (
          <button type="button" className="btn btn-primary btn-block" disabled={saving} onClick={finish}>
            Uz sākumlapu
          </button>
        )}
      </div>
    </>
  );
}
