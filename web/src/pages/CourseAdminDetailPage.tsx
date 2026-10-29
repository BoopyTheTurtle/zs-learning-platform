import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { Group } from "../auth/types";
import GroupsPanel from "../courseadmin/GroupsPanel";
import { countQuestions } from "../courseadmin/logic";
import ModuleCard from "../courseadmin/ModuleCard";
import PublishPanel from "../courseadmin/PublishPanel";
import type { Counts } from "../courseadmin/types";
import type { Course } from "../courses/types";
import type { Proposal, Question } from "../questions/types";
import { localized } from "../ui/code";
import "../courseadmin.css";

type AdminCourse = Course & { published_at?: string | null };

/**
 * One course for the content owner and instructors (ADR-0015): publication, groups, and each
 * module with its deck, its questions, and the AI drafting button. The page only reads and asks;
 * core decides and writes the audit events.
 */
export default function CourseAdminDetailPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { courseId = "" } = useParams();
  const { get, hasRole } = useAuth();
  const isOwner = hasRole("content_owner");
  const isInstructor = hasRole("instructor");

  const [course, setCourse] = useState<AdminCourse | null>(null);
  const [failedStatus, setFailedStatus] = useState<number | null | false>(false);
  const [questions, setQuestions] = useState<Record<string, Question[] | null>>({});
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [open, setOpen] = useState<Proposal | null>(null);

  const loadQuestions = useCallback(
    (moduleId: string) =>
      get<Question[]>(`/v1/modules/${moduleId}/questions`)
        .then((list) => setQuestions((known) => ({ ...known, [moduleId]: list })))
        .catch(() => setQuestions((known) => ({ ...known, [moduleId]: null }))),
    [get],
  );

  const loadCourse = useCallback(async () => {
    const [loaded, requests] = await Promise.all([
      get<AdminCourse>(`/v1/courses/${courseId}`),
      get<Proposal[]>(`/v1/proposals?${new URLSearchParams({ kind: "course_publication", status: "draft", course_id: courseId })}`).catch(
        () => [] as Proposal[],
      ),
    ]);
    setCourse(loaded);
    setOpen(requests.find((p) => p.kind === "course_publication") ?? null);
    return loaded;
  }, [get, courseId]);

  useEffect(() => {
    let live = true;
    setCourse(null);
    setFailedStatus(false);
    setQuestions({});
    loadCourse()
      .then((loaded) => {
        if (live) for (const module of loaded.modules) void loadQuestions(module.id);
      })
      .catch((error: { status?: number }) => live && setFailedStatus(error.status ?? null));
    // The group labels are optional: without them the page shows the group IDs.
    setGroups(null);
    get<Group[]>("/v1/groups")
      .then((list) => live && setGroups(list))
      .catch(() => live && setGroups([]));
    return () => {
      live = false;
    };
  }, [get, courseId, loadCourse, loadQuestions]);

  if (failedStatus !== false) {
    return (
      <>
        <Link className="back" to="/admin/courses">
          ← {t("courseAdmin.back")}
        </Link>
        <p role="alert" className="error">
          {failedStatus === 404 ? t("courseAdmin.notFound") : t("courseAdmin.loadError")}
        </p>
      </>
    );
  }
  if (!course) return <p className="muted">{t("common.loading")}</p>;

  const counts: Record<string, Counts> = {};
  for (const [id, list] of Object.entries(questions)) if (list) counts[id] = countQuestions(list);

  return (
    <>
      <Link className="back" to="/admin/courses">
        ← {t("courseAdmin.back")}
      </Link>
      <h1>{localized(course.title, lang)}</h1>
      {course.safety_critical && (
        <p>
          <span className="badge badge-warn">{t("courseAdmin.safetyCritical")}</span>
        </p>
      )}

      <div className="ca-top">
        <PublishPanel
          course={course}
          counts={counts}
          open={open}
          isOwner={isOwner}
          onChanged={() => void loadCourse().catch(() => undefined)}
        />
        <GroupsPanel
          key={course.id}
          course={course}
          groups={groups}
          canAssign={isInstructor}
          onSaved={(saved) => setCourse((current) => current && { ...current, group_ids: saved.group_ids })}
        />
      </div>

      <h2>{t("courseAdmin.modules.heading")}</h2>
      {course.modules.length === 0 ? (
        <p className="panel-quiet">{t("courseAdmin.modules.none")}</p>
      ) : (
        <div className="ca-modules">
          {course.modules.map((module) => (
            <ModuleCard
              key={module.id}
              module={module}
              questions={questions[module.id]}
              showQueueLink={isOwner}
              onDrafted={(id) => void loadQuestions(id)}
            />
          ))}
        </div>
      )}
    </>
  );
}
