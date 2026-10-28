import { useState, type ReactNode } from "react";
import type { Role } from "../accessStore";
import DeskProfile from "./DeskProfile";
import { Icon, SimBadge, Topo } from "../ui";

export interface DeskNavItem {
  id: string;
  label: string;
  icon: Parameters<typeof Icon>[0]["name"];
  count?: number;
}

/** Desktop layout shared by the instructor, commander, and pilot views. */
export function DeskShell({
  role,
  nav,
  active,
  onNav,
  me,
  children,
}: {
  role: string;
  me?: { id: string; role: Role };
  nav: DeskNavItem[];
  active: string;
  onNav: (id: string) => void;
  children: ReactNode;
}) {
  const [profile, setProfile] = useState(false);
  return (
    <div className="desk">
      <aside className="desk-side">
        <div className="stack side-extra" style={{ gap: "0.2rem" }}>
          <span className="eyebrow">ZS mācību platforma</span>
          <strong>{role}</strong>
        </div>
        <nav aria-label={`${role} navigācija`}>
          {nav.map((n) => (
            <button key={n.id} type="button" className={!profile && active === n.id ? "active" : ""} aria-current={!profile && active === n.id ? "page" : undefined} onClick={() => {
                setProfile(false);
                onNav(n.id);
              }}>
              <Icon name={n.icon} size={18} />
              <span className="grow">{n.label}</span>
              {n.count ? <span className="badge badge-warn">{n.count}</span> : null}
            </button>
          ))}
        </nav>
        <div className="side-foot">
          {me && (
            <button type="button" className={`profile-btn${profile ? " active" : ""}`} onClick={() => setProfile(true)}>
              <Icon name="users" size={16} />
              <span className="grow">Profils</span>
              <span className="mono faint">{me.id}</span>
            </button>
          )}
          <SimBadge>Demo</SimBadge>
        </div>
      </aside>
      <main className="desk-main">
        <div className="crumbs" aria-label="Atrašanās vieta">
          <span>ZS mācību platforma</span>/<span>{role}</span>/<b>{profile ? "Profils" : nav.find((n) => n.id === active)?.label}</b>
        </div>
        <Topo seed={9} height={48} label={role.toUpperCase()} />
        {profile && me ? <DeskProfile id={me.id} role={me.role} /> : children}
      </main>
    </div>
  );
}

export function DeskHead({ title, sub, right }: { title: string; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="desk-head">
      <div className="stack" style={{ gap: "0.3rem" }}>
        <h1>{title}</h1>
        {sub && <p className="muted small">{sub}</p>}
      </div>
      {right}
    </div>
  );
}

export function Kpi({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: "crit" | "ok" }) {
  return (
    <div className="card kpi stack" style={{ gap: "0.35rem" }}>
      <span className="small muted">{label}</span>
      <span className="value" style={{ color: tone === "crit" ? "#e3a29d" : tone === "ok" ? "var(--olive-light)" : undefined }}>
        {value}
      </span>
      {note && <span className="tiny faint">{note}</span>}
    </div>
  );
}

export function fmtDate(iso: string): string {
  const d = new Date(iso);
  return `${String(d.getDate()).padStart(2, "0")}.${String(d.getMonth() + 1).padStart(2, "0")}. ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
