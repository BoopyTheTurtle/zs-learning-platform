import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { DismissReason, Suggestion } from "./types";

const REASONS: DismissReason[] = ["not_a_problem", "already_fixed", "intended", "too_few_answers", "other"];

/** The text of one number-based reason, from the evidence that raised the suggestion. */
function evidenceText(t: (key: string, options?: Record<string, unknown>) => string, s: Suggestion): string {
  const e = s.evidence as Record<string, number | string>;
  switch (s.kind) {
    case "high_miss_rate":
      return t("questions.suggestions.evidence.high_miss_rate", { ...e });
    case "ai_overridden":
      return t("questions.suggestions.evidence.ai_overridden", { ...e });
    case "dead_distractor":
      return t("questions.suggestions.evidence.dead_distractor", { ...e });
    default:
      return t("questions.suggestions.evidence.unanswered_topic", { ...e });
  }
}

/** Where accepting leads: the course admin page, where the owner edits the question. */
function openHref(s: Suggestion): string {
  if (s.target.type === "question" && s.target.course_id) return `/admin/courses/${s.target.course_id}`;
  return "/documents";
}

/**
 * The suggestions tab of the question queue (ANA-03, PRN-07). Core raises a suggestion by rule from
 * the numbers; a content owner accepts it (this page then offers the editor) or dismisses it with a
 * reason. Neither decision changes content: the audit event is core's, and any edit still goes
 * through the usual approval.
 */
export default function SuggestionsTab() {
  const { t } = useTranslation();
  const { get, post } = useAuth();
  const [items, setItems] = useState<Suggestion[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [accepted, setAccepted] = useState<Suggestion[]>([]);
  const [dismissing, setDismissing] = useState<string | null>(null);
  const [reason, setReason] = useState<DismissReason>("not_a_problem");
  const [note, setNote] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    let live = true;
    get<Suggestion[]>("/v1/suggestions?status=open")
      .then((list) => live && setItems(list))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [get]);

  // The question's own text names it; a question that cannot be read shows a plain label.
  useEffect(() => {
    for (const s of items ?? []) {
      const id = s.target.question_id;
      if (!id || texts[id] !== undefined) continue;
      get<{ text: { lv: string; en?: string } }>(`/v1/questions/${id}`)
        .then((q) => setTexts((known) => ({ ...known, [id]: q.text.lv })))
        .catch(() => setTexts((known) => ({ ...known, [id]: "" })));
    }
  }, [get, items]);

  const drop = useCallback((id: string) => setItems((list) => list && list.filter((s) => s.id !== id)), []);

  async function accept(s: Suggestion) {
    setErrors(({ [s.id]: _, ...rest }) => rest);
    try {
      const done = await post<Suggestion>(`/v1/suggestions/${s.id}/accept`, {});
      drop(s.id);
      setAccepted((list) => [...list, done]);
    } catch {
      setErrors((e) => ({ ...e, [s.id]: t("questions.suggestions.error") }));
    }
  }

  async function dismiss(s: Suggestion) {
    setErrors(({ [s.id]: _, ...rest }) => rest);
    try {
      await post<Suggestion>(`/v1/suggestions/${s.id}/dismiss`, { reason, ...(note.trim() ? { note: note.trim() } : {}) });
      drop(s.id);
      setDismissing(null);
      setNote("");
    } catch {
      setErrors((e) => ({ ...e, [s.id]: t("questions.suggestions.error") }));
    }
  }

  function title(s: Suggestion): string {
    if (s.target.type === "topic") return s.target.topic ?? "";
    const text = texts[s.target.question_id ?? ""];
    return text || t("questions.suggestions.unknownQuestion");
  }

  return (
    <section aria-label={t("questions.tabs.suggestions")}>
      <p className="muted">{t("questions.suggestions.intro")}</p>
      {failed && (
        <p role="alert" className="error">
          {t("errors.generic")}
        </p>
      )}
      {!failed && items === null && <p className="muted">{t("common.loading")}</p>}
      {items && items.length === 0 && accepted.length === 0 && (
        <p className="panel-quiet">{t("questions.suggestions.empty")}</p>
      )}

      {accepted.map((s) => (
        <p key={s.id} className="notice" role="status">
          {t("questions.suggestions.accepted", { title: title(s) })}{" "}
          <a href={openHref(s)}>{t(`questions.suggestions.open.${s.target.type}`)}</a>
        </p>
      ))}

      {items && items.length > 0 && (
        <ul className="qq-suggestions">
          {items.map((s) => (
            <li key={s.id}>
              <span className="badge badge-warn">{t(`questions.suggestions.kind.${s.kind}`)}</span>
              {s.target.question_version && (
                <span className="faint small"> {t("questions.version", { n: s.target.question_version })}</span>
              )}
              <p className="qq-suggestion-title">{title(s)}</p>
              <p className="muted small">{evidenceText(t, s)}</p>
              {errors[s.id] && (
                <p role="alert" className="error small">
                  {errors[s.id]}
                </p>
              )}
              {dismissing === s.id ? (
                <div className="qq-dismiss">
                  <label>
                    <span>{t("questions.suggestions.reason")}</span>
                    <select value={reason} onChange={(e) => setReason(e.target.value as DismissReason)}>
                      {REASONS.map((r) => (
                        <option key={r} value={r}>
                          {t(`questions.suggestions.reasons.${r}`)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    <span>{t("questions.suggestions.note")}</span>
                    <input type="text" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
                  </label>
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => void dismiss(s)}>
                    {t("questions.suggestions.confirmDismiss")}
                  </button>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => setDismissing(null)}>
                    {t("questions.suggestions.cancel")}
                  </button>
                </div>
              ) : (
                <div className="qq-suggestion-actions">
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => void accept(s)}>
                    {t("questions.suggestions.accept")}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => {
                      setDismissing(s.id);
                      setReason("not_a_problem");
                      setNote("");
                    }}
                  >
                    {t("questions.suggestions.dismiss")}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
