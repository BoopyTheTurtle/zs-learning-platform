import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./locales/en.json";
import lv from "./locales/lv.json";
import { storedLaunchLocale } from "./lti/launch";

// Latvian first (LNG-01); English second. Add keys to both files together.
// A tab that a learning platform launched keeps the language of its launch (#258).
i18n.use(initReactI18next).init({
  resources: { lv: { translation: lv }, en: { translation: en } },
  lng: storedLaunchLocale() ?? "lv",
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

export default i18n;
