import { useTranslation } from "react-i18next";
import { useCoreGet } from "../auth/useCoreGet";
import { displayCode } from "../ui/code";

/** The contract's `LtiGradePost`: one score core posts to the platform's gradebook. */
export interface GradePost {
  id: string;
  attempt_id: string;
  test_id: string;
  learner_id: string;
  score_percent: number | null;
  grading_progress: "Pending" | "FullyGraded";
  state: "pending" | "sent" | "failed";
  tries: number;
  last_tried_at: string | null;
  last_error: "platform_unreachable" | "token_refused" | "line_item_missing" | "score_refused" | null;
  created_at: string;
}

/**
 * Grade return for one group (#260, INT-03): what core sent to the learning platform's gradebook
 * and, above all, what it could not send. It reads core's outbox
 * (`GET /v1/groups/{id}/lti/grade-posts`). A group that no platform course maps to has no posts,
 * and then the panel shows nothing.
 */
export default function GradeReturnPanel({ groupId }: { groupId: string }) {
  const { t, i18n } = useTranslation();
  const posts = useCoreGet<GradePost[]>(`/v1/groups/${encodeURIComponent(groupId)}/lti/grade-posts?limit=200`);
  if (posts.state !== "ready" || posts.data.length === 0) return null;

  const count = (state: GradePost["state"]) => posts.data.filter((post) => post.state === state).length;
  const open = posts.data.filter((post) => post.state !== "sent");
  const failed = count("failed");

  return (
    <section className="panel" aria-labelledby="grade-return-title">
      <h2 id="grade-return-title">{t("gradeReturn.title")}</h2>
      <p className="small muted">{t("gradeReturn.note")}</p>
      <p>
        <span className="badge badge-ok">{t("gradeReturn.sent", { count: count("sent") })}</span>{" "}
        <span className="badge">{t("gradeReturn.pending", { count: count("pending") })}</span>{" "}
        <span className={failed > 0 ? "badge badge-crit" : "badge"}>{t("gradeReturn.failed", { count: failed })}</span>
      </p>
      {failed > 0 && <p role="alert">{t("gradeReturn.failedNote")}</p>}
      {open.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">{t("gradeReturn.col.learner")}</th>
                <th scope="col">{t("gradeReturn.col.score")}</th>
                <th scope="col">{t("gradeReturn.col.state")}</th>
                <th scope="col">{t("gradeReturn.col.tries")}</th>
                <th scope="col">{t("gradeReturn.col.reason")}</th>
                <th scope="col">{t("gradeReturn.col.lastTry")}</th>
              </tr>
            </thead>
            <tbody>
              {open.map((post) => (
                <tr key={post.id}>
                  <td>{displayCode(post.learner_id)}</td>
                  <td>{post.score_percent === null ? t("gradeReturn.awaiting") : `${post.score_percent} %`}</td>
                  <td>
                    <span className={post.state === "failed" ? "badge badge-crit" : "badge"}>{t(`gradeReturn.state.${post.state}`)}</span>
                  </td>
                  <td>{post.tries}</td>
                  <td>{post.last_error ? t(`gradeReturn.error.${post.last_error}`) : ""}</td>
                  <td className="nowrap">{post.last_tried_at ? new Date(post.last_tried_at).toLocaleString(i18n.language) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
