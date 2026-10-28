import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import Icon from "./Icon";

/** Marks a screen or part that is a stand-in: nothing behind it is real data. */
export function SimBadge({ children }: { children?: ReactNode }) {
  const { t } = useTranslation();
  return <span className="badge badge-sim">{children ?? t("common.simulated")}</span>;
}

export function Meter({ value, label, crit = false }: { value: number; label: string; crit?: boolean }) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div
      className={`bar${crit ? " crit" : ""}`}
      role="meter"
      aria-valuenow={clamped}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={label}
    >
      <span style={{ width: `${Math.max(2, clamped)}%` }} />
    </div>
  );
}

/** The arrow at the end of a primary button; the text stays left-aligned. */
export function ArrowBox() {
  return (
    <span className="arrow-box">
      <Icon name="arrow" size={14} />
    </span>
  );
}
