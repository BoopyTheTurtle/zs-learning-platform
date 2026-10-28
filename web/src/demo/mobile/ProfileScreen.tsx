import { useState } from "react";
import { Link } from "react-router-dom";
import { grantState, LEVELS, useAccess } from "../accessStore";
import { DEMO_LEARNER_ID } from "../data/seed";
import { resetLearn } from "../learn";
import { Icon } from "../ui";
import { AppBar } from "./MobileShell";

const SQUAD = "1. vads";
const UNIT = "1. kājnieku rota";
const fmt = (d: string) => d.split("-").reverse().join(".");

/** The learner's profile: who they are in the system, who can see their data, and their own data. */
export default function ProfileScreen() {
  const access = useAccess();
  const [confirm, setConfirm] = useState(false);
  const [done, setDone] = useState(false);
  // Staff whose current access covers this learner.
  const viewers = access.grants.filter((g) => (g.scope === UNIT || g.scope === SQUAD) && (grantState(g) === "Aktīva" || grantState(g) === "Beidzas drīz"));

  return (
    <>
      <AppBar title="Profils" back="/demo/m" />
      <div className="phone-scroll stack-lg">
        <section className="panel-box">
          <span className="eyebrow">Tavs kods</span>
          <h1 className="mono" style={{ fontWeight: 400 }}>
            {DEMO_LEARNER_ID}
          </h1>
          <p className="small muted">
            Zemessargs · {SQUAD} · {UNIT} (demo)
          </p>
          <p className="small">Platformā tu esi tikai šis kods. Vārdu ar kodu sasaista vienības personāla sistēma, ne šī lietotne.</p>
        </section>

        <section className="stack" style={{ gap: "0.6rem" }}>
          <h2>Kas redz tavus datus</h2>
          <div className="list-rows">
            {viewers.map((g) => (
              <div key={g.id} style={{ alignItems: "flex-start" }}>
                <span className="grow">
                  {g.role} <span className="mono faint">{g.who}</span>
                  <small className="block muted">{LEVELS[g.level].sees}</small>
                  <small className="block faint">Piekļuve līdz {fmt(g.to)}</small>
                </span>
              </div>
            ))}
            <div style={{ alignItems: "flex-start" }}>
              <span className="grow">
                Administrators
                <small className="block muted">Pārvalda piekļuves. Tavas atbildes neredz.</small>
              </span>
            </div>
          </div>
          <p className="tiny faint">Katra tavu datu atvēršana tiek pierakstīta. Dati kalpo tikai mācību plānošanai.</p>
        </section>

        <section className="stack" style={{ gap: "0.6rem" }}>
          <h2>Tavi dati</h2>
          <Link to="/demo/m/progress" className="list-link">
            <span className="grow">Atbildes un kļūdas</span>
            <Icon name="arrow" size={16} />
          </Link>
          {!confirm ? (
            <button type="button" className="list-link" style={{ width: "100%", textAlign: "left" }} onClick={() => setConfirm(true)}>
              <span className="grow">{done ? "Progress šajā ierīcē notīrīts" : "Notīrīt progresu šajā ierīcē"}</span>
            </button>
          ) : (
            <div className="panel-box">
              <p className="small">Notīrīt izlasīto, testu rezultātus un scenārijus šajā ierīcē? Demo: tiks atjaunoti sākuma dati.</p>
              <div className="row">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    resetLearn();
                    setConfirm(false);
                    setDone(true);
                  }}
                >
                  Jā, notīrīt
                </button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirm(false)}>
                  Atcelt
                </button>
              </div>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
