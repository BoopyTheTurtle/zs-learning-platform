import { FormEvent, useCallback, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import AnswerView from "../knowledge/AnswerView";
import { highlight } from "../knowledge/highlight";
import { withDefaults } from "../knowledge/passage";
import PageViewer from "../knowledge/PageViewer";
import type { Passage, SearchResponse } from "../knowledge/types";
import { useAnswer } from "../knowledge/useAnswer";
import { ArrowBox } from "../ui/marks";
import "../search.css";

type Phase = "idle" | "busy" | "failed";

function Snippet({ text, query }: { text: string; query: string }) {
  return (
    <p className="search-snippet" lang="lv">
      {highlight(text, query).map((part, i) => (part.match ? <mark key={i}>{part.text}</mark> : part.text))}
    </p>
  );
}

/**
 * Search the published documents in Latvian (AST-07, DOC-11): a ranked list of passages with the
 * document, the page or slide, and a snippet; a click opens that page beside its neighbors. The
 * list holds only what the API returns, so clearance filtering stays in the service (RAG-04).
 * "Answer this" sends the same query to the cited-answer flow and is the secondary action.
 * The open page lives in the URL (?v=version&p=page), so a citation can link straight to it.
 */
export default function SearchPage() {
  const { t } = useTranslation();
  const { knowledge } = useAuth();
  const answer = useAnswer();
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  const versionId = params.get("v");
  const page = Number(params.get("p")) || 1;

  async function submit(event: FormEvent) {
    event.preventDefault();
    const q = query.trim();
    if (!q || phase === "busy") return;
    setPhase("busy");
    answer.clear();
    try {
      const found = await knowledge<SearchResponse>("/v1/search", {
        method: "POST",
        body: JSON.stringify({ query: q, top_k: 10 }),
      });
      setResponse({ ...found, results: (found.results ?? []).map(withDefaults) });
      setPhase("idle");
    } catch (error) {
      setResponse(null);
      // A 401 ends the session and the app shows the sign-in page; anything else is shown here.
      setPhase(error instanceof ApiError && error.status === 401 ? "idle" : "failed");
    }
  }

  function open(passage: Passage, element: HTMLElement) {
    opener.current = element;
    setParams({ v: passage.version_id, p: String(passage.page) });
  }

  const changePage = useCallback(
    (next: number) => versionId && setParams({ v: versionId, p: String(next) }, { replace: true }),
    [setParams, versionId],
  );
  const close = useCallback(() => {
    setParams({});
    window.setTimeout(() => opener.current?.focus(), 0);
  }, [setParams]);

  const results = response?.results ?? [];
  return (
    <>
      <h1>{t("search.title")}</h1>
      <p className="muted">{t("search.intro")}</p>
      <div className={versionId ? "search-layout has-viewer" : "search-layout"}>
        <div className="search-main stack-lg">
          <form onSubmit={submit} className="search-form" role="search">
            <label htmlFor="search-query">{t("search.query")}</label>
            <div className="search-row">
              <input
                id="search-query"
                type="search"
                maxLength={1000}
                autoComplete="off"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
              <button type="submit" className="btn btn-primary" disabled={phase === "busy" || !query.trim()}>
                {phase === "busy" ? t("search.searching") : t("search.submit")}
              </button>
            </div>
          </form>

          <div className="stack" aria-live="polite">
            {phase === "failed" && (
              <p role="alert" className="error">
                {t("errors.generic")}
              </p>
            )}
            {phase === "busy" && <p className="muted">{t("search.searching")}</p>}
            {response && phase !== "busy" && (
              <>
                <p data-testid="search-count">
                  {results.length === 0
                    ? t("search.none", { query: response.query })
                    : t("search.count", { count: results.length })}
                </p>
                {response.mode === "keyword" && results.length > 0 && (
                  <p className="notice" role="note">
                    {t("search.keywordMode")}
                  </p>
                )}
              </>
            )}
          </div>

          {response && phase !== "busy" && results.length > 0 && (
            <>
              <section className="search-answer stack" aria-label={t("search.answerHeading")}>
                <p className="muted small">{t("search.answerHint")}</p>
                {answer.off && (
                  <p className="notice warn" role="status">
                    {t("assistant.off")}
                  </p>
                )}
                <button
                  type="button"
                  className="btn btn-secondary btn-sm search-answer-btn"
                  disabled={answer.busy || answer.off}
                  onClick={() => void answer.ask(response.query)}
                >
                  <span>{answer.busy ? t("assistant.asking") : t("search.answer")}</span>
                  <ArrowBox />
                </button>
                <div className="stack-lg" aria-live="polite">
                  {answer.failed && <p role="alert">{t("errors.generic")}</p>}
                  {answer.result && <AnswerView result={answer.result} />}
                </div>
              </section>

              <ol className="search-results">
                {results.map((p) => {
                  const current = p.version_id === versionId && p.page === page;
                  return (
                    <li key={p.chunk_id} className={current ? "search-result is-current" : "search-result"}>
                      <h2 className="search-doc">{p.document_title}</h2>
                      <p className="small muted">
                        <span className="search-tag">{t(`clearance.${p.classification}`)}</span>{" "}
                        {t("search.version", { n: p.version_number })} · {t("search.page", { page: p.page })}
                        {p.heading_path.length > 0 && ` · ${p.heading_path.join(" › ")}`}
                      </p>
                      <Snippet text={p.snippet} query={response.query} />
                      <button
                        type="button"
                        className="link-button"
                        aria-current={current || undefined}
                        onClick={(event) => open(p, event.currentTarget)}
                      >
                        {t("search.openPage", { page: p.page })}
                        <span className="visually-hidden"> — {p.document_title}</span>
                      </button>
                    </li>
                  );
                })}
              </ol>
            </>
          )}
          {!response && phase === "idle" && !versionId && (
            <p className="muted">
              {t("search.empty")} <Link to="/assistant">{t("search.toAssistant")}</Link>
            </p>
          )}
        </div>

        {versionId && (
          <aside className="search-viewer">
            <PageViewer versionId={versionId} page={page} onPageChange={changePage} onClose={close} autoFocus />
          </aside>
        )}
      </div>
    </>
  );
}
