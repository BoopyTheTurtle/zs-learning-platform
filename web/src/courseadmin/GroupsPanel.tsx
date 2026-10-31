import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Group } from "../auth/types";
import type { Course } from "../courses/types";
import { coreDetail, errorKey } from "./logic";

interface Props {
  course: Course;
  /** `GET /v1/groups`: for an instructor, the groups they belong to or instruct. Null while it loads. */
  groups: Group[] | null;
  /** Only an instructor writes a course (PATCH /v1/courses/{id}); the content owner reads. */
  canAssign: boolean;
  onSaved: (course: Course) => void;
}

/**
 * The groups whose learners see the course once it is published. Core takes the whole list and
 * accepts only groups the caller instructs, so the picker offers those, and says so when the course
 * holds groups the caller does not instruct: saving drops them.
 */
export default function GroupsPanel({ course, groups, canAssign, onSaved }: Props) {
  const { t } = useTranslation();
  const { patch } = useAuth();
  const known = groups ?? [];
  const mine = known.filter((g) => g.member_role === "instructor");
  const mineIds = new Set(mine.map((g) => g.id));
  const label = (id: string) => known.find((g) => g.id === id)?.label ?? id;
  const others = course.group_ids.filter((id) => !mineIds.has(id));

  // Until the instructor ticks something, the picker shows the course's own groups. Derived, not
  // copied at mount: the group list can arrive after the course.
  const [edited, setEdited] = useState<Set<string> | null>(null);
  const chosen = edited ?? new Set(course.group_ids.filter((id) => mineIds.has(id)));
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);

  function toggle(id: string, on: boolean) {
    setSaved(false);
    const next = new Set(chosen);
    if (on) next.add(id);
    else next.delete(id);
    setEdited(next);
  }

  async function save() {
    setBusy(true);
    setSaved(false);
    setFailure(null);
    try {
      onSaved(await patch<Course>(`/v1/courses/${course.id}`, { group_ids: [...chosen].sort() }));
      setEdited(null);
      setSaved(true);
    } catch (error) {
      setFailure(error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="ca-groups">
      <h2 id="ca-groups">{t("courseAdmin.groups.heading")}</h2>
      {!canAssign ? (
        <>
          <p className="muted small">{t("courseAdmin.groups.ownerView")}</p>
          {course.group_ids.length === 0 ? (
            <p>{t("courseAdmin.groups.none")}</p>
          ) : (
            <ul className="ca-groups">
              {course.group_ids.map((id) => (
                <li key={id}>{label(id)}</li>
              ))}
            </ul>
          )}
        </>
      ) : groups === null ? (
        <p className="muted">{t("common.loading")}</p>
      ) : (
        <>
          <p className="muted small">{t("courseAdmin.groups.help")}</p>
          {mine.length === 0 ? (
            <p>{t("courseAdmin.groups.noneYours")}</p>
          ) : (
            <ul className="ca-groups">
              {mine.map((group) => (
                <li key={group.id}>
                  <label className="qq-check">
                    <input type="checkbox" checked={chosen.has(group.id)} disabled={busy} onChange={(e) => toggle(group.id, e.target.checked)} />
                    <span>{group.label}</span>
                  </label>
                </li>
              ))}
            </ul>
          )}
          {others.length > 0 && <p className="notice warn">{t("courseAdmin.groups.others", { list: others.join(", ") })}</p>}
          <div className="ca-actions">
            <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void save()}>
              {t("courseAdmin.groups.save")}
            </button>
          </div>
        </>
      )}
      {saved && (
        <p className="notice" role="status">
          {t("courseAdmin.groups.saved")}
        </p>
      )}
      {failure !== null && (
        <p role="alert" className="error">
          {t(`courseAdmin.error.${errorKey(failure)}`)}
          {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
        </p>
      )}
    </section>
  );
}
