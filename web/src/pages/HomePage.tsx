import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";

export default function HomePage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  if (!user) return null;
  return (
    <>
      <h1>{t("home.title")}</h1>
      <dl className="facts">
        <dt>{t("home.id")}</dt>
        <dd>
          <code>{user.sub}</code>
        </dd>
        <dt>{t("home.roles")}</dt>
        <dd>{user.roles.map((role) => t(`roles.${role}`)).join(", ")}</dd>
        <dt>{t("home.clearance")}</dt>
        <dd>{t(`clearance.${user.clearance}`)}</dd>
      </dl>
    </>
  );
}
