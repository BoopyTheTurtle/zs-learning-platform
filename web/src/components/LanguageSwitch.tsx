import { useTranslation } from "react-i18next";

/** Latvian first, English second (LNG-01). Two buttons, one pressed. */
export default function LanguageSwitch() {
  const { t, i18n } = useTranslation();
  const current = i18n.language === "en" ? "en" : "lv";
  return (
    <div className="seg" role="group" aria-label={t("language.label")}>
      {(["lv", "en"] as const).map((lang) => (
        <button
          key={lang}
          type="button"
          lang={lang}
          aria-pressed={current === lang}
          aria-label={t(`language.${lang}`)}
          onClick={() => void i18n.changeLanguage(lang)}
        >
          {lang.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
