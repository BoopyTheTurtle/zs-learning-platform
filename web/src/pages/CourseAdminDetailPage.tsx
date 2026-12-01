import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { Group } from "../auth/types";
import AddModulePanel from "../courseadmin/AddModulePanel";
import FinalTestComposer from "../courseadmin/FinalTestComposer";
import GroupsPanel from "../courseadmin/GroupsPanel";
import { countQuestions, mayChange } from "../courseadmin/logic";
import ModuleCard from "../courseadmin/ModuleCard";
import PublishPanel from "../courseadmin/PublishPanel";
import type { Counts } from "../courseadmin/types";
import type { Course, Module } from "../courses/types";
import type { Proposal, Question } from "../questions/types";
import { localized } from "../ui/code";
import "../courseadmin.css";

type AdminCourse = Course & { published_at?: string | null };

/**
 * One course for the content owner and instructors (ADR-0015): publication, groups, and each
 * module with its deck, its questions, and the AI drafting button. An instructor also shapes an
 * unpublished course here (CNT-01): add a module from a document, edit, reorder, remove. Only the
 * course's owner and content owners change it (#305); another instructor reads it. The page only
 * reads and asks; core decides and writes the audit events.
 */
export default function CourseAdminDetailPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { courseId = "" } = useParams();
  const { get, put, hasRole, user } = useAuth();
  const isOwner = hasRole("content_owner");
  const isInstructor = hasRole("instructor");
  // `?document=<id>`: the instructor comes from an upload, and the picker opens on that document.
  const [search, setSearch] = useSearchParams();
  const offered = search.get("document");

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

  // Only the owning instructor writes the course (#305), and core refuses module changes on a
  // published one. A content owner authors questions on any course.
  const owns = mayChange(course, user?.sub, isInstructor, false);
  const canAuthor = mayChange(course, user?.sub, isInstructor, isOwner);
  const canShape = owns && course.status === "draft";
  const setModules = (modules: Module[]) => setCourse((current) => current && { ...current, modules });

  async function move(moduleId: string, delta: -1 | 1) {
    const ids = course!.modules.map((m) => m.id);
    const from = ids.indexOf(moduleId);
    const to = from + delta;
    if (from < 0 || to < 0 || to >= ids.length) return;
    [ids[from], ids[to]] = [ids[to], ids[from]];
    setModules(await put<Module[]>(`/v1/courses/${course!.id}/modules/order`, { module_ids: ids }));
  }

  function removed(moduleId: string) {
    // Core renumbers the rest; read its order, and fall back to our own count if the read fails.
    loadCourse().catch(() => setModules(course!.modules.filter((m) => m.id !== moduleId).map((m, i) => ({ ...m, position: i + 1 }))));
  }

  function added(module: Module) {
    setModules([...course!.modules, module]);
    void loadQuestions(module.id);
    if (offered) setSearch({}, { replace: true });
  }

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

      {isInstructor && !isOwner && !owns && <p className="notice">{t("courseAdmin.notYours")}</p>}

      <div className="ca-top">
        <PublishPanel
          course={course}
          counts={counts}
          open={open}
          isOwner={isOwner}
          canRequest={owns}
          onChanged={() => void loadCourse().catch(() => undefined)}
        />
        <GroupsPanel
          key={course.id}
          course={course}
          groups={groups}
          canAssign={owns}
          onSaved={(saved) => setCourse((current) => current && { ...current, group_ids: saved.group_ids })}
        />
      </div>

      <h2>{t("courseAdmin.modules.heading")}</h2>
      {owns && course.status === "published" && <p className="notice">{t("courseAdmin.modules.lockedInstructor")}</p>}
      {course.modules.length === 0 ? (
        <p className="panel-quiet">{canShape ? t("courseAdmin.modules.noneInstructor") : t("courseAdmin.modules.none")}</p>
      ) : (
        <div className="ca-modules">
          {course.modules.map((module, index) => (
            <ModuleCard
              key={module.id}
              module={module}
              questions={questions[module.id]}
              showQueueLink={isOwner}
              onDrafted={(id) => void loadQuestions(id)}
              canAuthor={canAuthor}
              canSetTest={owns}
              manage={
                canShape
                  ? {
                      first: index === 0,
                      last: index === course.modules.length - 1,
                      onMove: (delta) => move(module.id, delta),
                      onSaved: (saved) => setModules(course.modules.map((m) => (m.id === saved.id ? saved : m))),
                      onRemoved: removed,
                    }
                  : undefined
              }
            />
          ))}
        </div>
      )}
      {canShape && (
        <div className="ca-add">
          <AddModulePanel key={course.id} courseId={course.id} documentId={offered} onAdded={added} />
        </div>
      )}

      <div className="ca-add">
        <FinalTestComposer
          key={course.id}
          course={course}
          questions={questions}
          canCompose={owns}
          onChanged={() => void loadCourse().catch(() => undefined)}
        />
      </div>
    </>
  );
}
