import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Course, CourseSummary } from "../courses/types";
import { errorKey } from "../questions/errors";
import QuestionDetail from "../questions/QuestionDetail";
import type { Actions } from "../questions/QuestionDetail";
import SuggestionsTab from "../questionstats/SuggestionsTab";
import { awaitsMedicalReviewer, isQuestionProposal } from "../questions/types";
import type { Proposal, Question, QuestionPatch, QuestionProposal } from "../questions/types";
import { localized } from "../ui/code";
import "../questions.css";

type Lang = "lv" | "en";

function excerpt(text: string): string {
  return text.length > 110 ? `${text.slice(0, 107)}…` : text;
}

/**
 * The content owner's question queue (CNT-02, CNT-03, ADR-0015). It lists the draft questions,
 * AI-drafted or written by hand, per course and module. Each one shows beside its source page,
 * and the owner approves, edits, or discards it; "approve selected" does the first for many at
 * once. Core publishes on approval and writes the audit event; this page only asks. An edit keeps
 * the question a draft until it is approved.
 */
export default function QuestionQueuePage() {
  const { t, i18n } = useTranslation();
  const lang: Lang = i18n.language === "en" ? "en" : "lv";
  const { get, post, patch, del } = useAuth();

  // The course admin page links here with ?course= and ?module=, so the queue opens on that module.
  const [courseId, setCourseId] = useState(() => new URLSearchParams(window.location.search).get("course") ?? "");
  const [moduleId, setModuleId] = useState(() => new URLSearchParams(window.location.search).get("module") ?? "");
  const [catalog, setCatalog] = useState<CourseSummary[]>([]);
  const [courses, setCourses] = useState<Record<string, Course>>({});
  const [proposals, setProposals] = useState<QuestionProposal[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [itemErrors, setItemErrors] = useState<Record<string, string>>({});
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkMessage, setBulkMessage] = useState<string | null>(null);
  const [tab, setTab] = useState<"drafts" | "suggestions">(() =>
    new URLSearchParams(window.location.search).get("tab") === "suggestions" ? "suggestions" : "drafts",
  );

  useEffect(() => {
    get<CourseSummary[]>("/v1/catalog/courses")
      .then(setCatalog)
      .catch(() => undefined); // the filter then offers only "all courses"
  }, [get]);

  useEffect(() => {
    let live = true;
    setFailed(false);
    const query = new URLSearchParams({ kind: "question", status: "draft" });
    if (courseId) query.set("course_id", courseId);
    if (moduleId) query.set("module_id", moduleId);
    get<Proposal[]>(`/v1/proposals?${query}`)
      .then((list) => {
        if (!live) return;
        const questions = list.filter(isQuestionProposal);
        setProposals(questions);
        setChecked(new Set());
        setItemErrors({});
        setSelectedId((current) => (questions.some((p) => p.id === current) ? current : null));
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [get, courseId, moduleId, reload]);

  // Course details give the module titles for the headings and the module filter.
  const wanted = useMemo(() => {
    const ids = new Set(proposals?.map((p) => p.course_id) ?? []);
    if (courseId) ids.add(courseId);
    return [...ids].filter((id) => !courses[id]);
  }, [proposals, courseId, courses]);
  useEffect(() => {
    for (const id of wanted) {
      get<Course>(`/v1/courses/${id}`)
        .then((course) => setCourses((known) => ({ ...known, [id]: course })))
        .catch(() => undefined); // the heading falls back to a plain "Module"
    }
  }, [get, wanted.join(",")]);

  // The reading order and the item on show, for `remove` to pick the neighbor of a decided item.
  const reading = useRef<{ order: string[]; shown: string | null }>({ order: [], shown: null });

  const remove = useCallback((id: string) => {
    const { order, shown } = reading.current;
    if (shown === id) {
      const at = order.indexOf(id);
      setSelectedId(order[at + 1] ?? order[at - 1] ?? null);
    }
    setProposals((list) => list && list.filter((p) => p.id !== id));
    setChecked((set) => {
      const next = new Set(set);
      next.delete(id);
      return next;
    });
  }, []);

  const actions: Actions = useMemo(
    () => ({
      approve: async (proposal) => {
        const decided = await post<Proposal>(`/v1/proposals/${proposal.id}/approve`, {});
        if (decided?.status === "draft" && isQuestionProposal(decided)) {
          // The question waits for the medical reviewer (#244): it stays here, marked as such.
          setProposals((list) => list && list.map((p) => (p.id === proposal.id ? decided : p)));
          return;
        }
        remove(proposal.id);
      },
      save: async (proposal, body: QuestionPatch) => {
        const question = await patch<Question>(`/v1/questions/${proposal.question.id}`, body);
        setProposals((list) => list && list.map((p) => (p.id === proposal.id ? { ...p, question } : p)));
      },
      discard: async (proposal) => {
        await del(`/v1/questions/${proposal.question.id}`);
        remove(proposal.id);
      },
    }),
    [post, patch, del, remove],
  );

  async function approveChecked() {
    if (!proposals || bulkBusy) return;
    const batch = proposals.filter((p) => checked.has(p.id) && !awaitsMedicalReviewer(p));
    setBulkBusy(true);
    setBulkMessage(null);
    setItemErrors({});
    let approved = 0;
    const errors: Record<string, string> = {};
    for (const proposal of batch) {
      try {
        await actions.approve(proposal);
        approved += 1;
      } catch (failure) {
        errors[proposal.id] = t(`questions.error.${errorKey(failure)}`);
      }
    }
    setItemErrors(errors);
    setBulkMessage(t("questions.bulk.done", { approved, failed: batch.length - approved }));
    setBulkBusy(false);
  }

  function toggle(id: string, on: boolean) {
    setChecked((set) => {
      const next = new Set(set);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  // In reading order: by course, then module position, then oldest first. The first one is on show
  // until the owner picks another; a decided one drops out and its neighbor takes its place.
  const list = useMemo(() => {
    const position = (p: QuestionProposal) =>
      courses[p.course_id]?.modules.find((m) => m.id === p.question.module_id)?.position ?? Number.MAX_SAFE_INTEGER;
    return [...(proposals ?? [])].sort(
      (a, b) =>
        a.course_id.localeCompare(b.course_id) ||
        position(a) - position(b) ||
        a.question.module_id.localeCompare(b.question.module_id) ||
        a.created_at.localeCompare(b.created_at),
    );
  }, [proposals, courses]);
  const shownId = list.some((p) => p.id === selectedId) ? selectedId : (list[0]?.id ?? null);
  reading.current = { order: list.map((p) => p.id), shown: shownId };
  const allChecked = list.length > 0 && list.every((p) => checked.has(p.id));
  const selected = list.find((p) => p.id === shownId) ?? null;

  const filterCourse = courses[courseId];
  function heading(moduleKey: string, cId: string): string {
    const course = courses[cId];
    const module = course?.modules.find((m) => m.id === moduleKey);
    if (!course || !module) return t("questions.moduleFallback");
    return `${localized(course.title, lang)} · ${t("questions.module", { n: module.position, title: localized(module.title, lang) })}`;
  }

  const groups = new Map<string, QuestionProposal[]>();
  for (const proposal of list) {
    const key = proposal.question.module_id;
    groups.set(key, [...(groups.get(key) ?? []), proposal]);
  }

  return (
    <>
      <h1>{t("questions.title")}</h1>
      <p className="muted">{t("questions.intro")}</p>

      <div role="tablist" className="qq-tabs" aria-label={t("questions.tabs.label")}>
        {(["drafts", "suggestions"] as const).map((name) => (
          <button
            key={name}
            type="button"
            role="tab"
            aria-selected={tab === name}
            className={tab === name ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm"}
            onClick={() => setTab(name)}
          >
            {t(`questions.tabs.${name}`)}
          </button>
        ))}
      </div>

      {tab === "suggestions" ? (
        <SuggestionsTab />
      ) : (
        <>
      <div className="qq-filters">
        <label>
          <span>{t("questions.filter.course")}</span>
          <select
            value={courseId}
            onChange={(e) => {
              setProposals(null);
              setCourseId(e.target.value);
              setModuleId("");
            }}
          >
            <option value="">{t("questions.filter.allCourses")}</option>
            {catalog.map((course) => (
              <option key={course.id} value={course.id}>
                {localized(course.title, lang)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>{t("questions.filter.module")}</span>
          <select
            value={moduleId}
            disabled={!filterCourse}
            onChange={(e) => {
              setProposals(null);
              setModuleId(e.target.value);
            }}
          >
            <option value="">{t("questions.filter.allModules")}</option>
            {(filterCourse?.modules ?? []).map((module) => (
              <option key={module.id} value={module.id}>
                {t("questions.module", { n: module.position, title: localized(module.title, lang) })}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => {
            setProposals(null);
            setReload((n) => n + 1);
          }}
        >
          {t("questions.refresh")}
        </button>
        {proposals && (
          <span className="muted small" aria-live="polite">
            {t("questions.count", { count: list.length })}
          </span>
        )}
      </div>

      {failed && (
        <p role="alert" className="error">
          {t("errors.generic")}
        </p>
      )}
      {!failed && proposals === null && <p className="muted">{t("common.loading")}</p>}
      {proposals && list.length === 0 && <p className="panel-quiet">{t("questions.empty")}</p>}

      {list.length > 0 && (
        <div className="qq-layout">
          <aside className="qq-list" aria-label={t("questions.listLabel")}>
            <div className="qq-bulk">
              <label className="qq-check">
                <input
                  type="checkbox"
                  checked={allChecked}
                  disabled={bulkBusy}
                  onChange={(e) => setChecked(e.target.checked ? new Set(list.map((p) => p.id)) : new Set())}
                />
                <span>{t("questions.bulk.all")}</span>
              </label>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={checked.size === 0 || bulkBusy}
                onClick={() => void approveChecked()}
              >
                {t("questions.bulk.approve", { count: checked.size })}
              </button>
            </div>
            {bulkMessage && (
              <p className="notice" role="status">
                {bulkMessage}
              </p>
            )}

            {[...groups].map(([key, items]) => (
              <section key={key} aria-labelledby={`qq-g-${key}`}>
                <h2 id={`qq-g-${key}`} className="qq-group">
                  {heading(key, items[0].course_id)}
                </h2>
                <ul className="qq-items">
                  {items.map((proposal) => {
                    const q = proposal.question;
                    return (
                      <li key={proposal.id} className={proposal.id === shownId ? "selected" : undefined}>
                        <input
                          type="checkbox"
                          checked={checked.has(proposal.id)}
                          disabled={bulkBusy}
                          aria-label={t("questions.select", { text: excerpt(q.text.lv) })}
                          onChange={(e) => toggle(proposal.id, e.target.checked)}
                        />
                        <button
                          type="button"
                          className="qq-item"
                          aria-current={proposal.id === shownId ? "true" : undefined}
                          onClick={() => setSelectedId(proposal.id)}
                        >
                          <span className="qq-item-text">{excerpt(q.text.lv)}</span>
                          <span className="qq-item-meta">
                            {q.origin === "ai" && <span className="badge badge-warn">{t("questions.aiDrafted")}</span>}
                            {awaitsMedicalReviewer(proposal) && <span className="badge">{t("questions.medical.pending")}</span>}
                            <span className="faint small">
                              {t(`questions.type.${q.type}`)} · {t("questions.version", { n: q.version })}
                            </span>
                          </span>
                          {itemErrors[proposal.id] && <span className="error small">{itemErrors[proposal.id]}</span>}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
          </aside>

          {selected && (
            <QuestionDetail
              key={`${selected.id}`}
              proposal={selected}
              actions={actions}
              note={itemErrors[selected.id] ?? null}
            />
          )}
        </div>
      )}
        </>
      )}
    </>
  );
}
