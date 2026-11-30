import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Module } from "../courses/types";
import { errorKey } from "../questions/errors";
import QuestionEditor from "../questions/QuestionEditor";
import type { Question, QuestionPatch, QuestionType } from "../questions/types";

const TYPES: QuestionType[] = ["single", "multi", "free_text"];

/** An empty question of one type for the editor: three options to fill, or one expected point. */
function blank(module: Module, type: QuestionType): Question {
  return {
    id: `new-${module.id}-${type}`,
    module_id: module.id,
    version: 1,
    status: "draft",
    origin: "human",
    type,
    critical: false,
    tier: "CLS",
    text: { lv: "" },
    explanation: { lv: "" },
    ...(type === "free_text"
      ? { expected_points: [{ lv: "" }], grader: "human" as const }
      : { options: [1, 2, 3].map(() => ({ id: "", text: { lv: "" }, correct: false })) }),
    source: { document_id: module.document_id, version_id: module.version_id, page: 1 },
    topics: [],
    created_by: "",
    created_at: "",
    updated_at: "",
  };
}

interface Props {
  module: Module;
  onCreated: (question: Question) => void;
  onCancel: () => void;
}

/**
 * A question written by hand (CNT-01, LRN-12): one of the three types, with the slide that holds
 * the answer (CNT-03). POST /v1/modules/{id}/questions files it as a draft with an open proposal;
 * nothing here sets a status, and the content owner approves it in the queue. The fields are the
 * question editor's own, started from an empty question of the chosen type.
 */
export default function NewQuestionForm({ module, onCreated, onCancel }: Props) {
  const { t } = useTranslation();
  const { post } = useAuth();
  const [type, setType] = useState<QuestionType>("single");
  const [page, setPage] = useState("1");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const max = module.page_count;
  const headingId = `ca-new-question-${module.id}`;

  async function save(patch: QuestionPatch) {
    const n = Number(page);
    if (!Number.isInteger(n) || n < 1 || (max !== null && n > max)) {
      setError(max === null ? t("courseAdmin.questions.pageInvalidUnknown") : t("courseAdmin.questions.pageInvalid", { max }));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { level, ...fields } = patch;
      const created = await post<Question>(`/v1/modules/${module.id}/questions`, {
        type,
        ...fields,
        ...(level != null ? { level } : {}),
        source: { document_id: module.document_id, version_id: module.version_id, page: n },
      });
      onCreated(created);
    } catch (failure) {
      const key = errorKey(failure);
      setError(t(`questions.error.${key === "invalid" ? "invalidSave" : key}`));
      setBusy(false);
    }
  }

  return (
    <section className="panel ca-new-question" aria-labelledby={headingId}>
      <h4 id={headingId}>{t("courseAdmin.questions.writeHeading")}</h4>
      <p className="muted small">{t("courseAdmin.questions.writeIntro")}</p>
      {/* A change of type starts the form afresh: options and expected points do not convert. */}
      <QuestionEditor
        key={type}
        question={blank(module, type)}
        busy={busy}
        error={error}
        label={t("courseAdmin.questions.writeHeading")}
        note={t("questions.edit.stillDraftAuthor")}
        saveLabel={t("courseAdmin.questions.create")}
        onSave={(patch) => void save(patch)}
        onCancel={onCancel}
      >
        <label>
          <span>{t("courseAdmin.questions.type")}</span>
          <select value={type} disabled={busy} onChange={(e) => setType(e.target.value as QuestionType)}>
            {TYPES.map((value) => (
              <option key={value} value={value}>
                {t(`questions.type.${value}`)}
              </option>
            ))}
          </select>
        </label>
        <div>
          <label>
            <span>{max === null ? t("courseAdmin.questions.pageUnknown") : t("courseAdmin.questions.page", { max })}</span>
            <input
              type="number"
              inputMode="numeric"
              min={1}
              max={max ?? undefined}
              value={page}
              disabled={busy}
              aria-describedby={`${headingId}-page-help`}
              onChange={(e) => setPage(e.target.value)}
            />
          </label>
          <small id={`${headingId}-page-help`} className="muted">
            {t("courseAdmin.questions.pageHelp")}
          </small>
        </div>
      </QuestionEditor>
    </section>
  );
}
