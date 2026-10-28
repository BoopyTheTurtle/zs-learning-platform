import { useState } from "react";
import { grantState, LEVELS, requestAccess, ROLE_LEVEL, useAccess, type Level, type Role } from "../accessStore";
import { DeskHead } from "./DeskShell";

const fmt = (d: string) => d.split("-").reverse().join(".");
const SCOPES = ["1. kājnieku rota", "1. vads", "2. vads", "3. vads", "Štāba nodaļa"];

/** Staff profile: own access, what it covers and until when, and a way to ask for more. */
export default function DeskProfile({ id, role }: { id: string; role: Role }) {
  const access = useAccess();
  const mine = access.grants.filter((g) => g.who === id);
  const pending = access.requests.filter((r) => r.who === id);
  const active = mine.filter((g) => grantState(g) === "Aktīva" || grantState(g) === "Beidzas drīz");
  const [scope, setScope] = useState(SCOPES[0]);
  const [level, setLevel] = useState<Level>(ROLE_LEVEL[role]);
  const [reason, setReason] = useState("");
  const [sent, setSent] = useState(false);

  return (
    <>
      <DeskHead title="Profils" sub={`${id} · ${role}`} />
      <div className="grid-2" style={{ alignItems: "start" }}>
        <section className="panel-box">
          <h2>Tavas piekļuves</h2>
          <ol className="plain-list">
            {mine.map((g) => {
              const st = grantState(g);
              return (
                <li key={g.id}>
                  <span className="grow">
                    {g.scope} · {LEVELS[g.level].short} {LEVELS[g.level].name}
                    <small>{LEVELS[g.level].sees}</small>
                  </span>
                  <span className="tiny" style={{ textAlign: "right", color: st === "Aktīva" ? "var(--accent)" : "var(--flag)" }}>
                    {st}
                    <br />
                    <span className="faint">līdz {fmt(g.to)}</span>
                  </span>
                </li>
              );
            })}
          </ol>
          {active.some((g) => grantState(g) === "Beidzas drīz") && <p className="small" style={{ color: "var(--flag)" }}>Piekļuve drīz beigsies. Pieprasi pagarinājumu administratoram.</p>}
          <p className="tiny faint">Piekļuvi piešķir administrators uz noteiktu laiku. Katra personu datu atvēršana tiek pierakstīta.</p>
        </section>

        <section className="panel-box">
          <h2>Pieprasīt piekļuvi</h2>
          {sent ? (
            <p className="small">Pieprasījums nosūtīts administratoram.</p>
          ) : (
            <>
              <label className="field">
                Vienība
                <select value={scope} onChange={(e) => setScope(e.target.value)}>
                  {SCOPES.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                Līmenis
                <select value={level} onChange={(e) => setLevel(Number(e.target.value) as Level)}>
                  {([1, 2, 3] as Level[])
                    .filter((l) => l <= ROLE_LEVEL[role])
                    .map((l) => (
                      <option key={l} value={l}>
                        {LEVELS[l].short} · {LEVELS[l].name}
                      </option>
                    ))}
                </select>
              </label>
              <label className="field">
                Iemesls
                <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="piem., aizvietoju instruktoru 2. vadā" />
              </label>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                style={{ justifySelf: "start" }}
                disabled={!reason.trim()}
                onClick={() => {
                  requestAccess({ who: id, role, scope, level, reason });
                  setSent(true);
                }}
              >
                Nosūtīt pieprasījumu
              </button>
            </>
          )}
          {pending.length > 0 && (
            <ol className="plain-list">
              {pending.map((r) => (
                <li key={r.id}>
                  <span className="grow">
                    {r.scope} · {LEVELS[r.level].short}
                    <small>{r.reason}</small>
                  </span>
                  <span className="tiny faint">gaida</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </>
  );
}
