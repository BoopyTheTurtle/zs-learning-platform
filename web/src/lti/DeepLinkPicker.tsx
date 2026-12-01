import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import type { Course, CourseSummary } from "../courses/types";
import { localized } from "../ui/code";
import type { LtiTarget } from "./launch";

interface Choice {
  key: string;
  target: LtiTarget;
  title: string;
}

interface CourseChoices {
  id: string;
  title: string;
  choices: Choice[];
}

/** The contract's `LtiDeepLinkResponse`. */
interface DeepLinkAnswer {
  return_url: string;
  jwt: string;
}

const TOOLS: LtiTarget["target"][] = ["assistant", "search", "review_queue", "dashboard", "course_admin"];

interface Props {
  deepLink: { deep_link_id: string; accept_multiple: boolean };
}

/**
 * The content picker of a deep-linking launch (#259, INT-02). An instructor in the platform's
 * course chooses what to link: a published course, one of its modules, a module test, the final
 * test, or a tool. Core signs the choice (`POST /v1/lti/deep-link-response`), and the page posts
 * the signed answer to the platform's return URL as the form field `JWT`, which leaves this app.
 */
export default function DeepLinkPicker({ deepLink }: Props) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { get, post } = useAuth();
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<"used" | "expired" | "other" | null>(null);
  const [answer, setAnswer] = useState<DeepLinkAnswer | null>(null);
  const form = useRef<HTMLFormElement>(null);

  useEffect(() => {
    let live = true;
    // Staff see drafts in the catalogue; a link to a draft would open nothing for a learner.
    get<CourseSummary[]>("/v1/catalog/courses")
      .then((list) => Promise.all(list.filter((c) => c.status === "published").map((c) => get<Course>(`/v1/courses/${c.id}`))))
      .then((list) => live && setCourses(list))
      .catch(() => live && setLoadFailed(true));
    return () => {
      live = false;
    };
  }, [get]);

  // The signed answer goes to the platform by a form post, as Deep Linking 2.0 asks.
  useEffect(() => {
    if (answer) form.current?.submit();
  }, [answer]);

  const groups: CourseChoices[] = (courses ?? []).map((course) => {
    const name = localized(course.title, lang);
    const choices: Choice[] = [{ key: `course:${course.id}`, target: { target: "course", course_id: course.id }, title: name }];
    for (const module of course.modules) {
      const title = localized(module.title, lang);
      choices.push({ key: `module:${module.id}`, target: { target: "module", module_id: module.id }, title });
      choices.push({
        key: `module_test:${module.id}`,
        target: { target: "module_test", module_id: module.id },
        title: t("lti.picker.moduleTest", { title }),
      });
    }
    if (course.final_test_id) {
      choices.push({
        key: `final_test:${course.id}`,
        target: { target: "final_test", course_id: course.id },
        title: t("lti.picker.finalTest", { title: name }),
      });
    }
    return { id: course.id, title: name, choices };
  });
  const tools: Choice[] = TOOLS.map((tool) => ({ key: tool, target: { target: tool }, title: t(`lti.picker.tool.${tool}`) }));
  const all = [...groups.flatMap((group) => group.choices), ...tools];

  function toggle(key: string, on: boolean) {
    setFailure(null);
    if (!deepLink.accept_multiple) setChosen(on ? [key] : []);
    else setChosen(on ? [...chosen, key] : chosen.filter((other) => other !== key));
  }

  async function submit() {
    const items = all.filter((choice) => chosen.includes(choice.key)).map(({ target, title }) => ({ target, title: title.slice(0, 200) }));
    setBusy(true);
    setFailure(null);
    try {
      setAnswer(await post<DeepLinkAnswer>("/v1/lti/deep-link-response", { deep_link_id: deepLink.deep_link_id, items }));
    } catch (error) {
      const code = error instanceof ApiError ? error.body?.code : undefined;
      setFailure(code === "lti_deep_link_used" ? "used" : code === "lti_deep_link_unknown" ? "expired" : "other");
      setBusy(false);
    }
  }

  const input = (choice: Choice) => (
    <label key={choice.key} className="picker-choice">
      <input
        type={deepLink.accept_multiple ? "checkbox" : "radio"}
        name="lti-content"
        checked={chosen.includes(choice.key)}
        disabled={busy}
        onChange={(event) => toggle(choice.key, event.target.checked)}
      />
      <span>{choice.title}</span>
    </label>
  );

  if (answer) {
    return (
      <main className="launched-note">
        <p role="status">{t("lti.picker.returning")}</p>
        <form ref={form} method="post" action={answer.return_url}>
          <input type="hidden" name="JWT" value={answer.jwt} />
          <button type="submit" className="btn">
            {t("lti.picker.continue")}
          </button>
        </form>
      </main>
    );
  }

  return (
    <main className="launched-main picker">
      <h1>{t("lti.picker.title")}</h1>
      <p className="muted">{deepLink.accept_multiple ? t("lti.picker.introMany") : t("lti.picker.introOne")}</p>
      {loadFailed && (
        <p role="alert" className="error">
          {t("lti.picker.loadError")}
        </p>
      )}
      {!loadFailed && courses === null && <p className="muted">{t("common.loading")}</p>}
      {courses && courses.length === 0 && <p className="panel-quiet">{t("lti.picker.noCourses")}</p>}
      {groups.map((group) => (
        <fieldset key={group.id} className="picker-group">
          <legend>{group.title}</legend>
          {group.choices.map(input)}
        </fieldset>
      ))}
      <fieldset className="picker-group">
        <legend>{t("lti.picker.tools")}</legend>
        {tools.map(input)}
      </fieldset>
      {failure && (
        <p role="alert" className="error">
          {t(`lti.picker.error.${failure}`)}
        </p>
      )}
      <p>
        <button type="button" className="btn btn-primary" disabled={busy || chosen.length === 0} onClick={() => void submit()}>
          {t("lti.picker.submit", { count: chosen.length })}
        </button>
      </p>
    </main>
  );
}
