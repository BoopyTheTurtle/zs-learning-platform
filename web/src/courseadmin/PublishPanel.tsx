import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Course } from "../courses/types";
import type { Proposal } from "../questions/types";
import { localized } from "../ui/code";
import { coreDetail, errorKey, modulesLackingApproval } from "./logic";
import type { Counts } from "./types";

interface Props {
  course: Course & { published_at?: string | null };
  counts: Record<string, Counts>;
  /** The open publication request, if any. */
  open: Proposal | null;
  /** The content owner approves; an instructor only asks. */
  isOwner: boolean;
  /** An instructor who does not own the course may not ask (#305). */
  canRequest?: boolean;
  /** Reload the course and its request after a change. */
  onChanged: () => void;
}

/**
 * Publication of one course (CNT-02, ADR-0015). Publishing is one act with one actor: the content
 * owner approves a `course_publication` proposal. An instructor creates the proposal. The owner's
 * "Publish" creates one when none is open and approves it at once; core checks the same rule and
 * writes the audit event. The button stays disabled, with the reason beside it, while a module
 * lacks an approved question.
 */
export default function PublishPanel({ course, counts, open, isOwner, canRequest = true, onChanged }: Props) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { post } = useAuth();
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [failure, setFailure] = useState<unknown>(null);

  const published = course.status === "published";
  const lacking = modulesLackingApproval(course.modules, counts);
  const loaded = course.modules.every((m) => counts[m.id] !== undefined);
  const blocked = course.modules.length === 0 || lacking.length > 0;

  async function run(action: () => Promise<void>, message: string) {
    setBusy(true);
    setDone(null);
    setFailure(null);
    try {
      await action();
      setDone(message);
      onChanged();
    } catch (error) {
      setFailure(error);
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }

  const publish = () =>
    run(async () => {
      const proposal = open ?? (await post<Proposal>("/v1/proposals", { kind: "course_publication", course_id: course.id }));
      await post(`/v1/proposals/${proposal.id}/approve`, {});
    }, t("courseAdmin.publish.done"));
  const request = () =>
    run(async () => {
      await post("/v1/proposals", { kind: "course_publication", course_id: course.id });
    }, t("courseAdmin.publish.requested"));
  const unpublish = () =>
    run(async () => {
      await post(`/v1/courses/${course.id}/unpublish`);
    }, t("courseAdmin.publish.unpublished"));

  return (
    <section className="panel" aria-labelledby="ca-publish">
      <h2 id="ca-publish">{t("courseAdmin.publish.heading")}</h2>
      <p>
        <span className={published ? "badge badge-ok" : "badge"}>{t(`courseAdmin.status.${published ? "published" : "draft"}`)}</span>{" "}
        {published ? t("courseAdmin.publish.publishedHelp") : t("courseAdmin.publish.draftHelp")}
        {published && course.published_at && ` ${t("courseAdmin.publish.publishedAt", { date: new Date(course.published_at).toLocaleDateString(lang) })}`}
      </p>

      {course.group_ids.length === 0 && <p className="notice warn">{t("courseAdmin.publish.noGroupsWarning")}</p>}

      {!published && (
        <>
          {blocked && (
            <div id="ca-publish-reason" className="notice warn">
              {course.modules.length === 0 ? (
                <p>{t("courseAdmin.publish.noModules")}</p>
              ) : (
                <>
                  <p>{t("courseAdmin.publish.lacking", { count: lacking.length })}</p>
                  <ul className="ca-lacking">
                    {lacking.map((m) => (
                      <li key={m.id}>{t("courseAdmin.module", { n: m.position, title: localized(m.title, lang) })}</li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          )}
          {open && <p className="notice">{isOwner ? t("courseAdmin.publish.pending") : t("courseAdmin.publish.requestPending")}</p>}
          {!isOwner && !open && <p className="muted small">{t("courseAdmin.publish.ownerOnly")}</p>}
          <div className="ca-actions">
            {isOwner ? (
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy || !loaded || blocked}
                aria-describedby={blocked ? "ca-publish-reason" : undefined}
                onClick={() => void publish()}
              >
                {t("courseAdmin.publish.publish")}
              </button>
            ) : (
              canRequest && (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy || !loaded || blocked || open !== null}
                  aria-describedby={blocked ? "ca-publish-reason" : undefined}
                  onClick={() => void request()}
                >
                  {t("courseAdmin.publish.request")}
                </button>
              )
            )}
          </div>
        </>
      )}

      {published && isOwner && (
        <div className="ca-actions">
          {asking ? (
            <>
              <p className="notice warn">{t("courseAdmin.publish.unpublishAsk")}</p>
              <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => void unpublish()}>
                {t("courseAdmin.publish.unpublishConfirm")}
              </button>
              <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setAsking(false)}>
                {t("courseAdmin.publish.cancel")}
              </button>
            </>
          ) : (
            <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => setAsking(true)}>
              {t("courseAdmin.publish.unpublish")}
            </button>
          )}
        </div>
      )}

      {done && (
        <p className="notice" role="status">
          {done}
        </p>
      )}
      {failure !== null && (
        <div role="alert" className="error">
          <p>{t(`courseAdmin.error.${errorKey(failure)}`)}</p>
          {coreDetail(failure) && <p className="faint small">{t("courseAdmin.publish.coreSays", { detail: coreDetail(failure) })}</p>}
        </div>
      )}
    </section>
  );
}
