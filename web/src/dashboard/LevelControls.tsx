import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { GroupLevelFloor, LearnerLevel } from "../courses/types";
import type { DashboardCourse } from "./types";
import { displayCode, localized } from "../ui/code";

const LEVELS = [1, 2, 3];

function levelPath(learnerId: string, courseId: string): string {
  return `/v1/learners/${encodeURIComponent(learnerId)}/courses/${encodeURIComponent(courseId)}/level`;
}

function floorPath(groupId: string, courseId: string): string {
  return `/v1/groups/${encodeURIComponent(groupId)}/courses/${encodeURIComponent(courseId)}/level-floor`;
}

/**
 * One learner's practice level in one course, for the instructor (LRN-05, #226). The instructor
 * picks a level and it stands until they clear it; each change is audited on the server. The
 * level steers practice only: no test, sequence, or access changes (PRN-07).
 */
export function LearnerLevelControl({ learnerId, course, lang }: { learnerId: string; course: DashboardCourse; lang: "lv" | "en" }) {
  const { t } = useTranslation();
  const { get, put, del } = useAuth();
  const [level, setLevel] = useState<LearnerLevel | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const path = levelPath(learnerId, course.id);

  useEffect(() => {
    let live = true;
    get<LearnerLevel>(path)
      .then((next) => live && setLevel(next))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [get, path]);

  async function change(value: string) {
    setBusy(true);
    setFailed(false);
    try {
      if (value === "") {
        await del(path);
        setLevel(await get<LearnerLevel>(path));
      } else {
        setLevel(await put<LearnerLevel>(path, { level: Number(value) }));
      }
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  const name = t("dashboard.level.learnerLabel", { learner: displayCode(learnerId), course: localized(course.title, lang) });
  if (level === null) return null;
  return (
    <span className="small block">
      <select aria-label={name} value={level.instructor_level ?? ""} disabled={busy} onChange={(event) => void change(event.target.value)}>
        <option value="">{t("dashboard.level.byRule", { level: level.instructor_level === null ? level.level : Math.max(level.own_level, level.group_floor ?? 1) })}</option>
        {LEVELS.map((n) => (
          <option key={n} value={n}>
            {t("dashboard.level.set", { level: n })}
          </option>
        ))}
      </select>
      {failed && (
        <span role="alert" className="error">
          {" "}
          {t("errors.generic")}
        </span>
      )}
    </span>
  );
}

/** The floor of the group in one course: no learner of the group practises below it (#226). */
export function GroupFloorControl({ groupId, course, lang }: { groupId: string; course: DashboardCourse; lang: "lv" | "en" }) {
  const { t } = useTranslation();
  const { get, put, del } = useAuth();
  const [floor, setFloor] = useState<GroupLevelFloor | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const path = floorPath(groupId, course.id);

  useEffect(() => {
    let live = true;
    get<GroupLevelFloor>(path)
      .then((next) => live && setFloor(next))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [get, path]);

  async function change(value: string) {
    setBusy(true);
    setFailed(false);
    try {
      if (value === "") {
        await del(path);
        setFloor(await get<GroupLevelFloor>(path));
      } else {
        setFloor(await put<GroupLevelFloor>(path, { level: Number(value) }));
      }
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  const name = t("dashboard.level.floorLabel", { course: localized(course.title, lang) });
  if (floor === null) return null;
  return (
    <li>
      <label className="row-between wrap">
        <span>{name}</span>
        <select aria-label={name} value={floor.level ?? ""} disabled={busy} onChange={(event) => void change(event.target.value)}>
          <option value="">{t("dashboard.level.noFloor")}</option>
          {LEVELS.map((n) => (
            <option key={n} value={n}>
              {t("dashboard.level.floor", { level: n })}
            </option>
          ))}
        </select>
      </label>
      {failed && (
        <span role="alert" className="error small">
          {t("errors.generic")}
        </span>
      )}
    </li>
  );
}
