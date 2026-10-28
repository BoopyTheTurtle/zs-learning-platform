import { useEffect, useRef, type ReactNode } from "react";
import { MARCH_ORDER, letterText, refLabel } from "./data/content";
import type { Phase, SlideRef } from "./data/types";

/* ---------- icons (inline, no icon font: closed mode) ---------- */

// Contour-line icons: drawn from map contours, profiles and survey marks, not a stock set.
const PATHS: Record<string, ReactNode> = {
  home: <><path d="M3.6 12.3c-.2-4.6 3.4-8.2 8.6-8.4 4.9-.2 8.4 3 8.3 7.6-.1 4.8-3.8 8.5-8.9 8.5-4.6 0-7.8-3.2-8-7.7z" /><path d="M7.4 12.1c0-2.7 2.1-4.7 5-4.7 2.7 0 4.6 1.8 4.5 4.4-.1 2.7-2.2 4.4-4.9 4.4-2.6 0-4.6-1.6-4.6-4.1z" /><path d="M10.6 12c.1-.9.8-1.5 1.6-1.4.8 0 1.4.7 1.3 1.5-.1.8-.8 1.3-1.6 1.3-.8-.1-1.4-.6-1.3-1.4z" /></>,
  play: <><path d="M6.2 12.4c-.3-3.4 2.3-6.3 5.9-6.4 3.3-.1 5.8 2.3 5.8 5.6 0 3.5-2.6 6.3-6.1 6.3-3.1 0-5.4-2.4-5.6-5.5z" /><path d="M12 1.8v4.4M12 17.9v4.3M1.8 12h4.4M17.9 12h4.3" /><circle cx="12" cy="12" r="1.1" fill="currentColor" stroke="none" /></>,
  chat: <><path d="M4.4 7.2c1.9-2.9 7.8-3.6 11.6-2.1 3.6 1.4 4.9 4.9 3.3 7.7-1.6 2.8-5.6 4-9.3 3.5l-4.4 3 .9-4.2C3.7 13.4 2.9 9.6 4.4 7.2z" /><path d="M8.3 10.3c.9-1.3 3.4-1.6 5.1-.9 1.5.6 2 1.9 1.2 3" /></>,
  chart: <><path d="M2.5 18.5c2.1-.4 3.1-2.9 4.9-3 1.6-.1 2.1 1.4 3.5.8 1.9-.8 2.4-5.4 4.6-6.6 1.5-.8 2.3.9 3.6-.4 1-1 1.6-3.1 2.4-4.3" /><path d="M2.5 21.3h19" strokeDasharray="1 2.2" /></>,
  book: <><path d="M2.5 6.6c2.3-1.6 4.2 1.4 6.8.1 2.7-1.4 4.3-1.6 6.6.3 1.9 1.5 3.6.6 5.6-.6" /><path d="M2.5 12c2.6-1.9 4.6 1.5 7.4.2 2.3-1.1 3.9-1.9 6.2-.1 1.9 1.4 3.4.5 5.4-.6" /><path d="M2.5 17.4c2.4-1.5 4.4 1.2 7 .2 2.6-1 4.2-1.8 6.5 0 1.9 1.5 3.5.6 5.5-.5" /></>,
  back: <path d="M15 5 8 12l7 7" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  check: <path d="M5 12.5 10 17l9-10" />,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  flame: <><path d="M3 18c3-1 4-5 7-5s4 3 7 3 3-2 4-3" /><path d="M3 21h18" strokeDasharray="1 2.2" /></>,
  sync: <path d="M20 12a8 8 0 0 1-14 5M4 12a8 8 0 0 1 14-5M18 3v4h-4M6 21v-4h4" />,
  wifiOff: <path d="M2 8.5a15 15 0 0 1 6-3M22 8.5a15 15 0 0 0-9-3.5M5 12a10 10 0 0 1 3-2M19 12a10 10 0 0 0-5-2.6M8.5 15.5a5 5 0 0 1 7 0M12 19h.01M3 3l18 18" />,
  shield: <><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z" /><path d="M8 12.5c1.4-1.2 2.6.6 4 0s2.6-1.2 4 0" /></>,
  target: <><path d="M6.2 12.4c-.3-3.4 2.3-6.3 5.9-6.4 3.3-.1 5.8 2.3 5.8 5.6 0 3.5-2.6 6.3-6.1 6.3-3.1 0-5.4-2.4-5.6-5.5z" /><circle cx="12" cy="12" r="1.1" fill="currentColor" stroke="none" /></>,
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
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth={1.3} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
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
  const color = tone === "red" ? "var(--red)" : tone === "sand" ? "var(--text)" : "var(--accent)";
  return (
    <div style={{ position: "relative", width: size, height: size, flex: "none" }}>
      <svg width={size} height={size} aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} stroke="var(--surface-3)" strokeWidth="4" fill="none" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          stroke={color}
          strokeWidth="4"
          fill="none"
          strokeLinecap="butt"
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
            <rect x={i * w + w * 0.2} y={height - Math.max(h, 3)} width={w * 0.6} height={Math.max(h, 3)} fill={last ? "var(--accent)" : v ? "var(--olive-muted)" : "var(--surface-3)"} />
            {showValues && (
              <text x={i * w + w / 2} y={height - h + 14} textAnchor="middle" style={{ fill: "var(--bg)", fontWeight: 600 }}>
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
export function LineChart({ points, labels, height = 160, min = 0, max = 100, unit = "%", color = "var(--accent)", second, width = 600 }: { points: number[]; labels: string[]; height?: number; min?: number; max?: number; unit?: string; color?: string; second?: { points: number[]; color: string }; width?: number }) {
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
          <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="var(--line)" />
          <text x={pad.l - 6} y={y(t) + 4} textAnchor="end">
            {t}
            {unit}
          </text>
        </g>
      ))}
      {second && <path d={path(second.points)} fill="none" stroke={second.color} strokeWidth="2.5" strokeDasharray="6 5" />}
      <path d={path(points)} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" />
      {points.map((v, i) => (
        <circle key={i} cx={x(i, points.length)} cy={y(v)} r="4" fill="var(--bg)" stroke={color} strokeWidth="2" />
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

/* ---------- topo strip: the signature design element ---------- */

const PERM = (() => {
  const p = Array.from({ length: 256 }, (_, i) => i);
  let q = 1873;
  for (let i = 255; i > 0; i--) {
    q = (q * 16807) % 2147483647;
    const j = q % (i + 1);
    [p[i], p[j]] = [p[j], p[i]];
  }
  return Uint8Array.from({ length: 512 }, (_, i) => p[i & 255]);
})();
const fade = (v: number) => v * v * (3 - 2 * v);
const rnd = (x: number, y: number) => PERM[(PERM[x & 255] + y) & 255] / 255;
function vnoise(x: number, y: number) {
  const xi = Math.floor(x), yi = Math.floor(y), u = fade(x - xi), v = fade(y - yi);
  const a = rnd(xi, yi), b = rnd(xi + 1, yi), c = rnd(xi, yi + 1), d = rnd(xi + 1, yi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
const fbm = (x: number, y: number) => vnoise(x, y) * 0.6 + vnoise(x * 2.1, y * 2.1) * 0.28 + vnoise(x * 4.3, y * 4.3) * 0.12;

function drawTopo(el: HTMLDivElement, canvas: HTMLCanvasElement, seed: number) {
  const W = el.clientWidth, H = el.clientHeight;
  const g = canvas.getContext("2d");
  if (!W || !H || !g) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = W * dpr;
  canvas.height = H * dpr;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const cs = getComputedStyle(el);
  const v = (n: string) => cs.getPropertyValue(n).trim();
  // survey grid
  g.strokeStyle = v("--strip-grid");
  g.lineWidth = 1;
  g.setLineDash([3, 4]);
  g.beginPath();
  for (let x = 48.5; x < W; x += 64) { g.moveTo(x, 0); g.lineTo(x, H); }
  for (let y = 24.5; y < H; y += 64) { g.moveTo(0, y); g.lineTo(W, y); }
  g.stroke();
  g.setLineDash([]);
  // contour lines: marching squares over value noise
  const st = 3, cols = Math.ceil(W / st) + 1, rows = Math.ceil(H / st) + 1, sc = 1 / 95;
  const f = new Float32Array(cols * rows);
  for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) f[j * cols + i] = fbm(i * st * sc + seed * 7.3, j * st * sc + seed * 3.1);
  type P = [number, number];
  for (let k = 0; k < 18; k++) {
    const lv = 0.18 + k * 0.036, strong = k % 6 === 3;
    g.lineWidth = strong ? 1.5 : 0.6;
    g.strokeStyle = strong ? v("--strip-strong") : v("--strip-line");
    g.beginPath();
    const seg = (p: P, q: P) => { g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); };
    for (let j = 0; j < rows - 1; j++) for (let i = 0; i < cols - 1; i++) {
      const a = f[j * cols + i], b = f[j * cols + i + 1], c = f[(j + 1) * cols + i + 1], d = f[(j + 1) * cols + i];
      const n = (a > lv ? 8 : 0) | (b > lv ? 4 : 0) | (c > lv ? 2 : 0) | (d > lv ? 1 : 0);
      if (!n || n === 15) continue;
      const x = i * st, y = j * st, lp = (p: number, q: number) => (lv - p) / (q - p);
      const T: P = [x + st * lp(a, b), y], R: P = [x + st, y + st * lp(b, c)], B: P = [x + st * lp(d, c), y + st], L: P = [x, y + st * lp(a, d)];
      switch (n) {
        case 1: case 14: seg(L, B); break;
        case 2: case 13: seg(B, R); break;
        case 3: case 12: seg(L, R); break;
        case 4: case 11: seg(T, R); break;
        case 5: seg(L, T); seg(B, R); break;
        case 6: case 9: seg(T, B); break;
        case 7: case 8: seg(L, T); break;
        case 10: seg(T, R); seg(L, B); break;
      }
    }
    g.stroke();
  }
}

/** A thin horizontal topographic strip with an optional map-sheet label. */
export function Topo({ seed = 1, label, height }: { seed?: number; label?: ReactNode; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const el = ref.current, c = canvasRef.current;
    if (!el || !c) return;
    drawTopo(el, c, seed);
    const redraw = () => drawTopo(el, c, seed);
    const ro = new ResizeObserver(redraw);
    ro.observe(el);
    window.addEventListener("zs-theme", redraw);
    return () => {
      ro.disconnect();
      window.removeEventListener("zs-theme", redraw);
    };
  }, [seed]);
  return (
    <div ref={ref} className="topo" style={height ? { height } : undefined} aria-hidden="true">
      <canvas ref={canvasRef} />
      {label && <span>{label}</span>}
    </div>
  );
}
