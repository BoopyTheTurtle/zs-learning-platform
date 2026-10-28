import { useTranslation } from "react-i18next";
import { SimBadge } from "../ui/marks";

/** Scenarios with AI grading are tickets #16 and #18. This tab stays so the layout is complete. */
export default function ScenariosPage() {
  const { t } = useTranslation();
  return (
    <>
      <div className="row-between wrap">
        <h1>{t("scenarios.title")}</h1>
        <SimBadge />
      </div>
      <div className="panel panel-quiet">
        <p>{t("scenarios.body")}</p>
        <p className="small">{t("scenarios.note")}</p>
      </div>
    </>
  );
}
