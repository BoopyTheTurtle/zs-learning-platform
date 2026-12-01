import { useTranslation } from "react-i18next";
import type { Coverage } from "./types";

/**
 * What a version's ingestion counted (DOC-10): sections found, characters extracted and indexed,
 * pages without text, and a warning where the two counts differ or a page holds no text. A version
 * stored before the count has none, and says so.
 */
export default function CoverageNote({ coverage }: { coverage: Coverage | null | undefined }) {
  const { t } = useTranslation();
  if (!coverage) return <p className="small muted">{t("coverage.none")}</p>;
  const missing = Math.max(0, coverage.chars_extracted - coverage.chars_indexed);
  return (
    <div className="stack small">
      <p className="muted">
        {t("coverage.summary", {
          sections: coverage.sections,
          extracted: coverage.chars_extracted.toLocaleString(),
          indexed: coverage.chars_indexed.toLocaleString(),
        })}
      </p>
      {coverage.warnings.includes("shortfall") && (
        <p role="alert" className="badge badge-warn">
          {t("coverage.shortfall", { missing: missing.toLocaleString(), extracted: coverage.chars_extracted.toLocaleString() })}
        </p>
      )}
      {coverage.warnings.includes("empty_pages") && (
        <p role="alert" className="badge badge-warn">
          {t("coverage.emptyPages", { count: coverage.empty_pages.length, pages: coverage.empty_pages.join(", ") })}
        </p>
      )}
    </div>
  );
}
