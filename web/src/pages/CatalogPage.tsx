import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useCoreGet } from "../auth/useCoreGet";
import type { CourseSummary } from "../courses/types";
import { localized } from "../ui/code";
import "../courses.css";

/** Kursi: the published courses of the learner's groups (LRN-09). The API filters by group; the page shows what it gets. */
export default function CatalogPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const courses = useCoreGet<CourseSummary[]>("/v1/catalog/courses");

  return (
    <>
      <h1>{t("courses.title")}</h1>
      {courses.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {courses.state === "error" && <p role="alert" className="error">{t("errors.generic")}</p>}
      {courses.state === "ready" && courses.data.length === 0 && (
        <div className="panel">
          <p>{t("courses.empty")}</p>
          <p className="muted small">{t("courses.emptyHint")}</p>
        </div>
      )}
      {courses.state === "ready" && courses.data.length > 0 && (
        <ul className="course-list">
          {courses.data.map((course) => (
            <li key={course.id}>
              <Link className="course-card" to={`/courses/${course.id}`}>
                <span className="eyebrow">{t("courses.moduleCount", { count: course.module_count })}</span>
                <span className="course-card-title">{localized(course.title, lang)}</span>
                <span className="course-card-open">{t("courses.open")} →</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
