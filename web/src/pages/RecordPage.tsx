import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Learner } from "../auth/types";
import { useCoreGet } from "../auth/useCoreGet";

/** A learner's own record: pseudonymous ID and groups. Progress joins it in later tickets. */
export default function RecordPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const record = useCoreGet<Learner>(user ? `/v1/learners/${encodeURIComponent(user.sub)}` : null);

  return (
    <>
      <h1>{t("record.title")}</h1>
      {record.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {record.state === "error" && <p role="alert">{t("errors.generic")}</p>}
      {record.state === "ready" && (
        <>
          <dl className="facts">
            <dt>{t("home.id")}</dt>
            <dd>
              <code>{record.data.id}</code>
            </dd>
            <dt>{t("groups.title")}</dt>
            <dd>
              {record.data.groups.length === 0
                ? t("groups.none")
                : record.data.groups.map((g) => g.label).join(", ")}
            </dd>
          </dl>
        </>
      )}
    </>
  );
}
