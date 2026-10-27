import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Group, LearnerRef } from "../auth/types";
import { useCoreGet } from "../auth/useCoreGet";

/** Instructors and administrators open a group to see its learners, by pseudonymous ID only. */
function Roster({ groupId }: { groupId: string }) {
  const { t } = useTranslation();
  const learners = useCoreGet<LearnerRef[]>(`/v1/groups/${encodeURIComponent(groupId)}/learners`);
  if (learners.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (learners.state === "error") return <p role="alert">{t("errors.generic")}</p>;
  if (learners.data.length === 0) return <p className="muted">{t("groups.noLearners")}</p>;
  return (
    <ul className="ids">
      {learners.data.map((learner) => (
        <li key={learner.id}>
          <code>{learner.id}</code>
        </li>
      ))}
    </ul>
  );
}

export default function GroupsPage() {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const groups = useCoreGet<Group[]>("/v1/groups");
  const [open, setOpen] = useState<string | null>(null);
  const canSeeRoster = hasRole("instructor", "admin");

  return (
    <>
      <h1>{t("groups.title")}</h1>
      {groups.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {groups.state === "error" && <p role="alert">{t("errors.generic")}</p>}
      {groups.state === "ready" && groups.data.length === 0 && <p className="muted">{t("groups.none")}</p>}
      {groups.state === "ready" && (
        <ul className="cards">
          {groups.data.map((group) => (
            <li key={group.id}>
              <div className="card-head">
                <span>
                  <strong>{group.label}</strong> <code>{group.id}</code>
                </span>
                {group.member_role && <span className="tag">{t(`roles.${group.member_role}`)}</span>}
              </div>
              {canSeeRoster && group.member_role !== "learner" && (
                <>
                  <button type="button" onClick={() => setOpen(open === group.id ? null : group.id)}>
                    {open === group.id ? t("groups.hideLearners") : t("groups.showLearners")}
                  </button>
                  {open === group.id && <Roster groupId={group.id} />}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
