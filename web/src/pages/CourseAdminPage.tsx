import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { Group } from "../auth/types";
import NewCourseForm from "../courseadmin/NewCourseForm";
import type { CourseSummary } from "../courses/types";
import { localized } from "../ui/code";
import "../courseadmin.css";

/**
 * Every course for the content owner and instructors, drafts included (GET /v1/catalog/courses
 * shows staff the drafts that learners never see). The detail page takes a course from draft to
 * visible. An instructor starts a course here (CNT-01): `?new=1` opens the form, and `?document=<id>`
 * carries a just-uploaded document on to the course that gets it as a module.
 */
export default function CourseAdminPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { get, hasRole } = useAuth();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const creating = search.get("new") === "1";
  const documentId = search.get("document");
  // Only an instructor creates a course (POST /v1/courses).
  const canCreate = hasRole("instructor");
  const carry = documentId ? `?${new URLSearchParams({ document: documentId })}` : "";
  const [courses, setCourses] = useState<CourseSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [groups, setGroups] = useState<Group[]>([]);

  useEffect(() => {
    let live = true;
    get<CourseSummary[]>("/v1/catalog/courses")
      .then((list) => live && setCourses(list))
      .catch(() => live && setFailed(true));
    // Labels are optional: a content owner belongs to no group and sees the IDs.
    get<Group[]>("/v1/groups")
      .then((list) => live && setGroups(list))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [get]);

  const label = (id: string) => groups.find((g) => g.id === id)?.label ?? id;

  return (
    <>
      <h1>{t("courseAdmin.title")}</h1>
      <p className="muted">{t("courseAdmin.intro")}</p>

      {canCreate && !creating && (
        <p>
          <Link className="btn btn-primary btn-sm" to={`/admin/courses?${new URLSearchParams({ new: "1", ...(documentId ? { document: documentId } : {}) })}`}>
            {t("courseAdmin.new")}
          </Link>
        </p>
      )}
      {canCreate && creating && (
        <NewCourseForm onCreated={(course) => navigate(`/admin/courses/${course.id}${carry}`)} onCancel={() => navigate(`/admin/courses${carry}`)} />
      )}
      {canCreate && documentId && !creating && <p className="notice">{t("courseAdmin.pickCourse")}</p>}

      {failed && (
        <p role="alert" className="error">
          {t("courseAdmin.loadError")}
        </p>
      )}
      {!failed && courses === null && <p className="muted">{t("common.loading")}</p>}
      {courses && courses.length === 0 && <p className="panel-quiet">{t("courseAdmin.empty")}</p>}

      {courses && courses.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">{t("courseAdmin.col.course")}</th>
                <th scope="col">{t("courseAdmin.col.status")}</th>
                <th scope="col">{t("courseAdmin.col.modules")}</th>
                <th scope="col">{t("courseAdmin.col.groups")}</th>
                <th scope="col">{t("courseAdmin.col.updated")}</th>
              </tr>
            </thead>
            <tbody>
              {courses.map((course) => (
                <tr key={course.id}>
                  <td>
                    <Link to={`/admin/courses/${course.id}${canCreate ? carry : ""}`}>{localized(course.title, lang)}</Link>
                  </td>
                  <td>
                    <span className={course.status === "published" ? "badge badge-ok" : "badge"}>{t(`courseAdmin.status.${course.status}`)}</span>
                  </td>
                  <td>{t("courseAdmin.modulesCount", { count: course.module_count })}</td>
                  <td>{course.group_ids.length === 0 ? <span className="muted">{t("courseAdmin.noGroups")}</span> : course.group_ids.map(label).join(", ")}</td>
                  <td className="nowrap">{new Date(course.updated_at).toLocaleDateString(lang)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
