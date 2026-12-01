import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import type { LearnerLevel } from "../courses/types";

const LEVELS = [1, 2, 3];

interface Props {
  courseId: string;
  /** Changes when the learner has answered: the rule may have moved the level, so read it again. */
  refreshKey: number;
}

/**
 * The learner's practice level in one course (LRN-01, LRN-05, #226): shown, and settable unless an
 * instructor's value stands. The server holds the rule and the floor; this shows what it answers.
 * The level steers practice only, and the text says so (PRN-07).
 */
export default function LevelPicker({ courseId, refreshKey }: Props) {
  const { t } = useTranslation();
  const { get, put } = useAuth();
  const [level, setLevel] = useState<LearnerLevel | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [changed, setChanged] = useState(false);
  const path = `/v1/courses/${encodeURIComponent(courseId)}/level`;

  useEffect(() => {
    let live = true;
    get<LearnerLevel>(path)
      .then((next) => live && setLevel(next))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [get, path, refreshKey]);

  async function change(value: string) {
    setBusy(true);
    setProblem(null);
    try {
      setLevel(await put<LearnerLevel>(path, { level: Number(value) }));
      setChanged(true);
    } catch (error) {
      const code = error instanceof ApiError && error.status === 409 ? error.body?.code : undefined;
      setProblem(code === "below_floor" ? t("practice.levelBelowFloor") : code === "level_locked" ? t("practice.levelLocked") : t("errors.generic"));
    }
    setBusy(false);
  }

  if (!level) return null;
  return (
    <section className="panel practice-level" aria-label={t("practice.levelTitle")}>
      <label className="row-between wrap">
        <span>{t("practice.yourLevel")}</span>
        <select aria-label={t("practice.yourLevel")} value={String(level.level)} disabled={busy || level.locked} onChange={(event) => void change(event.target.value)}>
          {LEVELS.map((n) => (
            <option key={n} value={n}>
              {t("practice.level", { level: n })}
            </option>
          ))}
        </select>
      </label>
      <p className="muted small">{t("practice.levelNote")}</p>
      {level.locked && <p className="muted small">{t("practice.levelLocked")}</p>}
      {!level.locked && level.group_floor !== null && <p className="muted small">{t("practice.levelFloor", { level: level.group_floor })}</p>}
      {changed && !problem && <p className="muted small">{t("practice.levelChanged")}</p>}
      {problem && (
        <p role="alert" className="error small">
          {problem}
        </p>
      )}
    </section>
  );
}
