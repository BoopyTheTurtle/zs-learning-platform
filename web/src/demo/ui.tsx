import type { ReactNode } from "react";
import { MARCH_ORDER, letterText, refLabel } from "./data/content";
import type { Phase, SlideRef } from "./data/types";

/* ---------- icons (inline, no icon font: closed mode) ---------- */

const PATHS: Record<string, ReactNode> = {
  home: <path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z" />,
  play: <path d="M7 4.5v15l12-7.5z" />,
  chat: <path d="M4 5h16v11H9l-5 4z" />,
  chart: <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />,
  book: <path d="M4 4h7a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4zM20 4h-5a3 3 0 0 0-3 3" />,
  back: <path d="M15 5 8 12l7 7" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  check: <path d="M5 12.5 10 17l9-10" />,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  flame: <path d="M12 3c1 4 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-3-1-6 1-9z" />,
  sync: <path d="M20 12a8 8 0 0 1-14 5M4 12a8 8 0 0 1 14-5M18 3v4h-4M6 21v-4h4" />,
  wifiOff: <path d="M2 8.5a15 15 0 0 1 6-3M22 8.5a15 15 0 0 0-9-3.5M5 12a10 10 0 0 1 3-2M19 12a10 10 0 0 0-5-2.6M8.5 15.5a5 5 0 0 1 7 0M12 19h.01M3 3l18 18" />,
  shield: <path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z" />,
  target: <path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 12h.01" />,
  inbox: <path d="M3 13h5l1 3h6l1-3h5M5 5h14l2 8v6H3v-6z" />,
  layers: <path d="m12 3 9 5-9 5-9-5zM3 13l9 5 9-5" />,
  list: <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />,
  users: <path d="M16 20v-1a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v1M9.5 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM21 20v-1a4 4 0 0 0-3-3.8M15.5 4.2a3.5 3.5 0 0 1 0 6.6" />,
  lock: <path d="M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4" />,
  info: <path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5h.01" />,
  send: <path d="M4 12 20 4l-6 16-3-7z" />,
  clock: <path d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2" />,
};

export function Icon({ name, size = 22, stroke = "currentColor" }: { name: keyof typeof PATHS; size?: number; stroke?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {PATHS[name]}
    </svg>
  );
}

/* ---------- status marks ---------- */

export function DemoBadge({ children = "DEMO dati" }: { children?: ReactNode }) {
  return <span className="badge badge-demo">{children}</span>;
}

export function DraftBadge({ children = "Gaida instruktora apstiprinājumu" }: { children?: ReactNode }) {
  return <span className="badge badge-draft">{children}</span>;
}

export function SimBadge({ children = "Simulēts" }: { children?: ReactNode }) {
  return <span className="badge badge-sim">{children}</span>;
}

export function SourceRef({ refs, quote }: { refs: SlideRef[]; quote?: string }) {
  return (
    <div className="source">
      <span className="eyebrow">Avots</span>
      {quote && <blockquote>«{quote}»</blockquote>}
      {refs.map((r) => (
        <span key={`${r.module}-${r.slide}`} className="small muted">
          {refLabel(r)} · LV TCCC, 2026
        </span>
      ))}
    </div>
  );
}

/* ---------- training navigation ---------- */

export function MarchRail({ current, done = [] }: { current?: string; done?: string[] }) {
  return (
    <div className="march" role="img" aria-label={`MARCH PAWS: pašreiz ${current ? letterText(current) : "nav"}`}>
      {MARCH_ORDER.map((l, i) => (
        <span key={l} className={[i > 4 ? "paws" : "", current === l ? "now" : done.includes(l) ? "done" : ""].join(" ")}>
          {letterText(l)}
        </span>
      ))}
    </div>
  );
}

const PHASES: Phase[] = ["CUF", "TFC", "TACEVAC"];

export function PhaseTabs({ phase }: { phase: Phase }) {
  const idx = PHASES.indexOf(phase);
  return (
    <div className="phase-tabs" aria-label={`Posms: ${phase}`}>
      {PHASES.map((p, i) => (
        <span key={p} className={i === idx ? "now" : i < idx ? "done" : ""}>
          {p}
        </span>
      ))}
    </div>
  );
}

/* ---------- small charts ---------- */

export function Ring({ value, size = 92, label, tone = "olive" }: { value: number; size?: number; label?: ReactNode; tone?: "olive" | "sand" | "red" }) {
  const r = (size - 10) / 2;
  const c = 2 * Math.PI * r;
  const color = tone === "red" ? "#b74b45" : tone === "sand" ? "#d8ccb5" : "#a9b796";
  return (
    <div style={{ position: "relative", width: size, height: size, flex: "none" }}>
      <svg width={size} height={size} aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} stroke="#303f39" strokeWidth="8" fill="none" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          stroke={color}
          strokeWidth="8"
          fill="none"
          strokeLinecap="round"
          strokeDasharray={`${(c * Math.max(0, Math.min(100, value))) / 100} ${c}`}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", textAlign: "center" }}>{label}</div>
    </div>
  );
}

export function Bars({ values, labels, height = 90, max, highlightLast = false, unit = "", showValues = false }: { values: number[]; labels: string[]; height?: number; max?: number; highlightLast?: boolean; unit?: string; showValues?: boolean }) {
  const top = max ?? Math.max(1, ...values);
  const W = 320;
  const w = W / values.length;
  return (
    <svg className="chart" width="100%" viewBox={`0 0 ${W} ${height + 20}`} role="img" aria-label={values.map((v, i) => `${labels[i]}: ${v}${unit}`).join(", ")}>
      {values.map((v, i) => {
        const h = (v / top) * height;
        const last = highlightLast && i === values.length - 1;
        return (
          <g key={i}>
            <rect x={i * w + w * 0.2} y={height - Math.max(h, 3)} width={w * 0.6} height={Math.max(h, 3)} rx="4" fill={last ? "#d8ccb5" : v ? "#7f8c71" : "#303f39"} />
            {showValues && (
              <text x={i * w + w / 2} y={height - h + 14} textAnchor="middle" style={{ fill: "#17201d", fontWeight: 700 }}>
                {v}
                {unit}
              </text>
            )}
          </g>
        );
      })}
      {labels.map((l, i) => (
        <text key={l + i} x={i * w + w / 2} y={height + 15} textAnchor="middle">
          {l}
        </text>
      ))}
    </svg>
  );
}

/** A line chart in a fixed viewBox; the SVG scales to its container. */
export function LineChart({ points, labels, height = 160, min = 0, max = 100, unit = "%", color = "#a9b796", second, width = 600 }: { points: number[]; labels: string[]; height?: number; min?: number; max?: number; unit?: string; color?: string; second?: { points: number[]; color: string }; width?: number }) {
  const W = width;
  const H = height;
  const pad = { l: 34, r: 12, t: 12, b: 24 };
  const x = (i: number, n: number) => pad.l + (i * (W - pad.l - pad.r)) / Math.max(1, n - 1);
  const y = (v: number) => pad.t + (1 - (v - min) / (max - min)) * (H - pad.t - pad.b);
  const path = (ps: number[]) => ps.map((v, i) => `${i ? "L" : "M"}${x(i, ps.length).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const ticks = [min, (min + max) / 2, max];
  return (
    <svg className="chart" width="100%" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={points.map((v, i) => `${labels[i]}: ${v}${unit}`).join(", ")}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="#303f39" />
          <text x={pad.l - 6} y={y(t) + 4} textAnchor="end">
            {t}
            {unit}
          </text>
        </g>
      ))}
      {second && <path d={path(second.points)} fill="none" stroke={second.color} strokeWidth="2.5" strokeDasharray="6 5" />}
      <path d={path(points)} fill="none" stroke={color} strokeWidth="3" strokeLinejoin="round" />
      {points.map((v, i) => (
        <circle key={i} cx={x(i, points.length)} cy={y(v)} r="4" fill="#17201d" stroke={color} strokeWidth="2.5" />
      ))}
      {labels.map((l, i) => (
        <text key={l + i} x={x(i, labels.length)} y={H - 6} textAnchor="middle">
          {l}
        </text>
      ))}
    </svg>
  );
}

export function Meter({ value, crit = false, label }: { value: number; crit?: boolean; label?: string }) {
  return (
    <div className={`bar${crit ? " crit" : ""}`} role="meter" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <span style={{ width: `${Math.max(2, Math.min(100, value))}%` }} />
    </div>
  );
}

/** A scene card: a flat, non-graphic illustration of the situation. */
export function SceneArt({ phase }: { phase: Phase }) {
  const sky = phase === "CUF" ? "#2a2f27" : phase === "TFC" ? "#25302b" : "#232c2f";
  return (
    <svg viewBox="0 0 360 150" width="100%" style={{ display: "block", width: "100%", height: "auto", aspectRatio: "360 / 150", flex: "none" }} aria-hidden="true">
      <rect width="360" height="150" fill={sky} />
      <path d="M0 95 L20 70 L35 92 L52 60 L70 92 L88 66 L104 94 L124 58 L142 92 L160 72 L178 95 L196 62 L214 94 L232 70 L250 92 L268 56 L288 94 L306 68 L324 92 L342 64 L360 90 V150 H0Z" fill="#33402f" />
      <path d="M0 112 Q90 100 180 112 T360 108 V150 H0Z" fill="#485744" />
      <path d="M120 150 L170 112 L200 112 L260 150Z" fill="#5b5a48" opacity="0.7" />
      {phase === "CUF" && (
        <g stroke="#d8ccb5" strokeWidth="1.5" opacity="0.7">
          <line x1="40" y1="78" x2="70" y2="84" />
          <line x1="300" y1="72" x2="276" y2="80" />
        </g>
      )}
      <g transform="translate(176 104)">
        <circle cx="0" cy="-14" r="6" fill="#d8ccb5" />
        <path d="M-9 -6 h18 v14 h-18z" fill="#7f8c71" />
        <path d="M-9 8 l-12 10 M9 8 l14 8" stroke="#7f8c71" strokeWidth="6" strokeLinecap="round" />
        <circle cx="19" cy="14" r="4.5" fill="none" stroke="#b74b45" strokeWidth="2.5" />
      </g>
      {phase === "TACEVAC" && <rect x="226" y="112" width="70" height="10" rx="3" fill="#7f8c71" />}
    </svg>
  );
}
