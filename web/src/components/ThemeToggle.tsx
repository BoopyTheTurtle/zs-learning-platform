import { useTranslation } from "react-i18next";
import { useTheme } from "../ui/theme";

/** Dark forest green or warm sand. The button names the theme it switches to. */
export default function ThemeToggle() {
  const { t } = useTranslation();
  const [theme, toggle] = useTheme();
  return (
    <button type="button" className="tool-btn" onClick={toggle}>
      {theme === "dark" ? t("theme.toLight") : t("theme.toDark")}
    </button>
  );
}
