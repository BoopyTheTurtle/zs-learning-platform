import { useEffect, useRef } from "react";
import type { ReactNode } from "react";

// The thin topographic strip is the only decoration: contour lines from value noise, drawn once
// per size and theme. Closed mode needs no image file.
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

/** A thin horizontal strip with an optional map-sheet label. */
export default function Topo({ seed = 1, label, height }: { seed?: number; label?: ReactNode; height?: number }) {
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
