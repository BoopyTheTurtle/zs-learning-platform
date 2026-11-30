import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import type { Course, Module } from "../courses/types";
import type { Question } from "../questions/types";
import { localized } from "../ui/code";
import { coreDetail, errorKey } from "./logic";
import type { FinalComposition, FinalTest } from "./types";

function whole(text: string): number | null {
  return /^\d+$/.test(text.trim()) ? Number(text) : null;
}

type Invalid = "passMark" | "attempts" | "count" | "noModule" | "noQuestion";

interface Props {
  course: Course;
  /** The questions of each module as the page loaded them; undefined while loading, null on failure. */
  questions: Record<string, Question[] | null | undefined>;
  /** Core lets instructors (and administrators) compose; a content owner reads. */
  canCompose: boolean;
  /** Reload the course after the test is created or deleted: `final_test_id` changed. */
  onChanged: () => void;
}

/**
 * The course's final test for its authors (LRN-09): what it is made of, and for an instructor the
 * composer. Two modes, as core has them: `random_per_module` draws so many approved questions from
 * each listed module on every attempt, `pick` fixes a list of approved questions. Creating calls
 * POST /v1/courses/{id}/final-test, changing PATCH /v1/tests/{id}, deleting DELETE /v1/tests/{id};
 * core checks the composition again and refuses to delete a test a learner has attempted.
 */
export default function FinalTestComposer({ course, questions, canCompose, onChanged }: Props) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { get, post, patch, del } = useAuth();
  const testId = course.final_test_id;

  const [test, setTest] = useState<FinalTest | null | "failed">(null);
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<"saved" | "deleted" | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [invalid, setInvalid] = useState<Invalid | null>(null);

  const [mode, setMode] = useState<FinalComposition["mode"]>("random_per_module");
  const [counts, setCounts] = useState<Record<string, string>>({});
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [mark, setMark] = useState("80");
  const [unlimited, setUnlimited] = useState(false);
  const [limit, setLimit] = useState("2");

  const load = useCallback(() => {
    if (!testId) return setTest(null);
    // The test this component just created is already here; keep it on screen while it reloads.
    setTest((current) => (current !== null && current !== "failed" && current.id === testId ? current : null));
    get<FinalTest>(`/v1/tests/${testId}`)
      .then(setTest)
      .catch(() => setTest("failed"));
  }, [get, testId]);
  useEffect(load, [load]);

  const known = test !== null && test !== "failed" ? test : null;
  const approved = (module: Module) => (questions[module.id] ?? []).filter((q) => q.status === "approved");
  const anyApproved = course.modules.some((m) => approved(m).length > 0);
  const questionsLoaded = course.modules.every((m) => questions[m.id] !== undefined);
  const moduleName = (module: Module) => t("courseAdmin.module", { n: module.position, title: localized(module.title, lang) });
  const attemptsText = (max: number | null) => (max === null ? t("courseAdmin.test.attemptsUnlimited") : t("courseAdmin.test.attemptsLimited", { count: max }));

  function startEditing() {
    const composition = known?.composition;
    setMode(composition?.mode ?? "random_per_module");
    setCounts(
      Object.fromEntries(
        course.modules.map((m) => {
          const stored = composition?.mode === "random_per_module" ? composition.per_module.find((e) => e.module_id === m.id)?.count : undefined;
          // A new test offers two questions per module, or what the module has.
          return [m.id, String(composition?.mode === "random_per_module" ? (stored ?? 0) : Math.min(2, approved(m).length))];
        }),
      ),
    );
    setPicked(new Set(composition?.mode === "pick" ? composition.question_ids : []));
    setMark(String(known?.pass_mark_percent ?? 80));
    setUnlimited(known ? known.max_attempts === null : false);
    setLimit(String(known?.max_attempts ?? 2));
    setInvalid(null);
    setFailure(null);
    setDone(null);
    setAsking(false);
    setEditing(true);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setFailure(null);
    const passMark = whole(mark);
    const attempts = unlimited ? null : whole(limit);
    const drawn = course.modules.map((m) => ({ module_id: m.id, count: whole(counts[m.id] ?? "0") }));
    const wrong: Invalid | null =
      passMark === null || passMark < 1 || passMark > 100
        ? "passMark"
        : !unlimited && (attempts === null || attempts < 1)
          ? "attempts"
          : mode === "pick"
            ? picked.size === 0
              ? "noQuestion"
              : null
            : drawn.some((d) => d.count === null)
              ? "count"
              : drawn.every((d) => d.count === 0)
                ? "noModule"
                : null;
    setInvalid(wrong);
    if (wrong) return;
    const composition: FinalComposition =
      mode === "pick"
        ? // In module order, then in the order the module lists them.
          { mode, question_ids: course.modules.flatMap((m) => approved(m).map((q) => q.id)).filter((id) => picked.has(id)) }
        : { mode, per_module: drawn.filter((d) => d.count! > 0).map((d) => ({ module_id: d.module_id, count: d.count! })) };
    const body = { pass_mark_percent: passMark, max_attempts: attempts, composition };
    setBusy(true);
    try {
      if (known) {
        setTest(await patch<FinalTest>(`/v1/tests/${known.id}`, body));
      } else {
        setTest(await post<FinalTest>(`/v1/courses/${course.id}/final-test`, body));
        onChanged();
      }
      setEditing(false);
      setDone("saved");
    } catch (error) {
      setFailure(error);
      if (error instanceof ApiError && error.body?.code === "final_test_exists") {
        // Someone composed it meanwhile: show theirs.
        setEditing(false);
        onChanged();
      }
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!known) return;
    setBusy(true);
    setFailure(null);
    setDone(null);
    try {
      await del(`/v1/tests/${known.id}`);
      setTest(null);
      setDone("deleted");
      onChanged();
    } catch (error) {
      setFailure(error);
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }

  function failureText(error: unknown): string {
    const code = error instanceof ApiError ? error.body?.code : undefined;
    if (code === "final_test_exists") return t("courseAdmin.final.error.exists");
    if (code === "has_attempts") return t("courseAdmin.final.error.hasAttempts");
    // Every 422 here is about the composition; core's own words follow in brackets.
    if (error instanceof ApiError && error.status === 422) return t("courseAdmin.final.error.invalid");
    return t(`courseAdmin.error.${errorKey(error)}`);
  }

  const failureNote = failure !== null && (
    <p role="alert" className="error">
      {failureText(failure)}
      {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
    </p>
  );

  return (
    <section className="panel ca-final" aria-labelledby="ca-final">
      <h2 id="ca-final">{t("courseAdmin.final.heading")}</h2>

      {testId && test === null && <p className="muted">{t("common.loading")}</p>}
      {test === "failed" && (
        <div className="ca-actions">
          <p role="alert" className="error">
            {t("courseAdmin.final.loadError")}
          </p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
            {t("courseAdmin.final.retry")}
          </button>
        </div>
      )}

      {!testId && !editing && (
        <>
          <p>{canCompose ? t("courseAdmin.final.none") : t("courseAdmin.final.noneOwner")}</p>
          {canCompose && questionsLoaded && !anyApproved && <p className="notice">{t("courseAdmin.final.needApproved")}</p>}
          {canCompose && anyApproved && (
            <div className="ca-actions">
              <button type="button" className="btn btn-primary btn-sm" onClick={startEditing}>
                {t("courseAdmin.final.compose")}
              </button>
            </div>
          )}
        </>
      )}

      {known && !editing && (
        <>
          {known.composition?.mode === "pick" ? (
            <p>{t("courseAdmin.final.summaryPick", { count: known.composition.question_ids.length })}</p>
          ) : (
            <>
              <p>{t("courseAdmin.final.summaryRandom")}</p>
              <ul className="ca-lacking">
                {(known.composition?.per_module ?? []).map((entry) => {
                  const module = course.modules.find((m) => m.id === entry.module_id);
                  return <li key={entry.module_id}>{t("courseAdmin.final.perModuleLine", { module: module ? moduleName(module) : entry.module_id, count: entry.count })}</li>;
                })}
              </ul>
            </>
          )}
          <p className="muted">{t("courseAdmin.final.settings", { mark: known.pass_mark_percent, attempts: attemptsText(known.max_attempts) })}</p>
          <p className="muted small">
            <span>{t("courseAdmin.final.available", { count: known.question_count })}</span> <span>{t("courseAdmin.final.opens")}</span>
          </p>
          {(known.unavailable_question_ids?.length ?? 0) > 0 && (
            <p className="notice warn">{t("courseAdmin.final.unavailable", { count: known.unavailable_question_ids!.length })}</p>
          )}
          {canCompose &&
            (asking ? (
              <div className="ca-actions">
                <p className="notice warn">{t("courseAdmin.final.deleteAsk")}</p>
                <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => void remove()}>
                  {t("courseAdmin.final.deleteYes")}
                </button>
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setAsking(false)}>
                  {t("courseAdmin.final.cancel")}
                </button>
              </div>
            ) : (
              <div className="ca-actions">
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={startEditing}>
                  {t("courseAdmin.final.edit")}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={busy}
                  onClick={() => {
                    setFailure(null);
                    setDone(null);
                    setAsking(true);
                  }}
                >
                  {t("courseAdmin.final.delete")}
                </button>
              </div>
            ))}
        </>
      )}

      {editing && (
        <form className="upload ca-form ca-final-form" aria-label={t("courseAdmin.final.formHeading")} onSubmit={(event) => void save(event)} noValidate>
          <fieldset className="qq-options">
            <legend>{t("courseAdmin.final.mode")}</legend>
            <label className="qq-check">
              <input type="radio" name="ca-final-mode" checked={mode === "random_per_module"} disabled={busy} onChange={() => setMode("random_per_module")} />
              <span>{t("courseAdmin.final.modeRandom")}</span>
            </label>
            <label className="qq-check">
              <input type="radio" name="ca-final-mode" checked={mode === "pick"} disabled={busy} onChange={() => setMode("pick")} />
              <span>{t("courseAdmin.final.modePick")}</span>
            </label>
            <p className="muted small">{t(mode === "pick" ? "courseAdmin.final.modePickHelp" : "courseAdmin.final.modeRandomHelp")}</p>
          </fieldset>

          {mode === "random_per_module" ? (
            <fieldset className="qq-options">
              <legend>{t("courseAdmin.final.perModule")}</legend>
              {course.modules.map((m) => (
                <label key={m.id}>
                  <span>{t("courseAdmin.final.perModuleField", { module: moduleName(m), approved: approved(m).length })}</span>
                  <input
                    type="number"
                    inputMode="numeric"
                    min={0}
                    value={counts[m.id] ?? "0"}
                    disabled={busy}
                    onChange={(e) => setCounts((current) => ({ ...current, [m.id]: e.target.value }))}
                  />
                </label>
              ))}
              <p className="muted small">{t("courseAdmin.final.perModuleHelp")}</p>
            </fieldset>
          ) : (
            <fieldset className="qq-options">
              <legend>{t("courseAdmin.final.pick")}</legend>
              {course.modules.map((m) => (
                <div key={m.id}>
                  <p className="qq-group">{moduleName(m)}</p>
                  {approved(m).length === 0 ? (
                    <p className="muted small">{t("courseAdmin.final.pickNone")}</p>
                  ) : (
                    <ul className="ca-groups">
                      {approved(m).map((q) => (
                        <li key={q.id}>
                          <label className="qq-check">
                            <input
                              type="checkbox"
                              checked={picked.has(q.id)}
                              disabled={busy}
                              onChange={(e) =>
                                setPicked((current) => {
                                  const next = new Set(current);
                                  if (e.target.checked) next.add(q.id);
                                  else next.delete(q.id);
                                  return next;
                                })
                              }
                            />
                            <span>{q.text.lv}</span>
                          </label>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
              <p className="muted small" aria-live="polite">
                {t("courseAdmin.final.picked", { count: picked.size })}
              </p>
            </fieldset>
          )}

          <label>
            <span>{t("courseAdmin.final.passMark")}</span>
            <input type="number" inputMode="numeric" min={1} max={100} value={mark} disabled={busy} onChange={(e) => setMark(e.target.value)} />
          </label>
          <label className="qq-check">
            <input type="checkbox" checked={unlimited} disabled={busy} onChange={(e) => setUnlimited(e.target.checked)} />
            <span>{t("courseAdmin.final.unlimited")}</span>
          </label>
          {!unlimited && (
            <label>
              <span>{t("courseAdmin.final.maxAttempts")}</span>
              <input type="number" inputMode="numeric" min={1} value={limit} disabled={busy} onChange={(e) => setLimit(e.target.value)} />
            </label>
          )}
          <p className="muted small">{t("courseAdmin.final.help")}</p>
          <div className="ca-actions">
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
              {busy ? t("courseAdmin.final.saving") : t("courseAdmin.final.save")}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setEditing(false)}>
              {t("courseAdmin.final.cancel")}
            </button>
          </div>
          {invalid && (
            <p role="alert" className="error">
              {t(`courseAdmin.final.invalid.${invalid}`)}
            </p>
          )}
          {failureNote}
        </form>
      )}

      {!editing && failureNote}
      {done && !editing && (
        <p className="notice" role="status">
          {t(done === "saved" ? "courseAdmin.final.saved" : "courseAdmin.final.deleted")}
        </p>
      )}
    </section>
  );
}
