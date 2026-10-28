import { useCallback, useEffect, useState } from "react";

export type Theme = "dark" | "light";

const KEY = "zs.theme";

function read(): Theme {
  try {
    const stored = localStorage.getItem(KEY);
    if (stored === "dark" || stored === "light") return stored;
  } catch {
    // Storage blocked: fall through to the default.
  }
  return "dark";
}

/** Apply the theme to the page; the topographic strip redraws on the `zs-theme` event. */
export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  window.dispatchEvent(new Event("zs-theme"));
}

/** Dark by default, warm light on request. The choice stays in this browser only. */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(read);
  useEffect(() => {
    applyTheme(theme);
  }, [theme]);
  const toggle = useCallback(() => {
    setTheme((current) => {
      const next = current === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(KEY, next);
      } catch {
        // The choice lasts until the page reloads.
      }
      return next;
    });
  }, []);
  return [theme, toggle];
}

/** Set the stored theme before the first paint, so the page does not flash dark. */
export function initTheme(): void {
  document.documentElement.dataset.theme = read();
}
