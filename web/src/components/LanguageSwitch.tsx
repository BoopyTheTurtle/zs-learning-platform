import { useTranslation } from "react-i18next";

export default function LanguageSwitch() {
  const { t, i18n } = useTranslation();
  return (
    <label className="language">
      <span>{t("language.label")}</span>
      <select value={i18n.language} onChange={(e) => i18n.changeLanguage(e.target.value)}>
        <option value="lv">{t("language.lv")}</option>
        <option value="en">{t("language.en")}</option>
      </select>
    </label>
  );
}
