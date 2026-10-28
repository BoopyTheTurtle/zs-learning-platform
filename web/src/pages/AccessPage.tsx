import { useTranslation } from "react-i18next";
import { SimBadge } from "../ui/marks";

/** Access grants and requests with end dates are ticket #58. The real endpoint changes roles only. */
export default function AccessPage() {
  const { t } = useTranslation();
  return (
    <>
      <div className="desk-head">
        <h1>{t("access.title")}</h1>
        <SimBadge />
      </div>
      <div className="desk-body">
        <div className="panel panel-quiet">
          <p>{t("access.body")}</p>
          <p className="small">{t("access.note")}</p>
        </div>
      </div>
    </>
  );
}
