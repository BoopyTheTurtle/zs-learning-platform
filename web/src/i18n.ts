import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./locales/en.json";
import lv from "./locales/lv.json";

// Latvian first (LNG-01); English second. Add keys to both files together.
i18n.use(initReactI18next).init({
  resources: { lv: { translation: lv }, en: { translation: en } },
  lng: "lv",
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

export default i18n;
