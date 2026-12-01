import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import type { Group } from "../auth/types";
import type { Doc } from "./types";

/** The longest group ID the document service accepts. */
const MAX_GROUP_ID = 64;

/** A group's label when core lists it, else its ID. */
export function groupLabel(groups: Group[], id: string): string {
  return groups.find((g) => g.id === id)?.label ?? id;
}

interface ChoiceProps {
  /** Core's `GET /v1/groups` for the caller. */
  groups: Group[];
  chosen: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
  /** Set for a plain form: each ticked box sends one `audience` field (the upload form). */
  name?: string;
}

/**
 * Tick the groups a document is for (DOC-06). The list holds the caller's groups, as core lists
 * them, and every group the document names already, so a group the caller does not see can still
 * be removed. A content owner or an administrator may also add a group by its ID; an instructor
 * names only their own groups, and the service refuses anything else.
 */
export function AudienceChoice({ groups, chosen, onChange, disabled, name }: ChoiceProps) {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const [typed, setTyped] = useState("");
  const ids = [...new Set([...groups.map((g) => g.id), ...chosen])];
  const curator = hasRole("content_owner", "admin");

  function toggle(id: string, on: boolean) {
    onChange(on ? [...chosen, id].sort() : chosen.filter((c) => c !== id));
  }

  function add() {
    const id = typed.trim();
    if (!id || id.length > MAX_GROUP_ID) return;
    if (!chosen.includes(id)) onChange([...chosen, id].sort());
    setTyped("");
  }

  return (
    <fieldset className="stack" disabled={disabled}>
      <legend>{t("documents.audience.legend")}</legend>
      <p className="muted small">{t("documents.audience.help")}</p>
      {ids.length === 0 ? (
        <p className="small">{t("documents.audience.noGroups")}</p>
      ) : (
        <ul className="ca-groups">
          {ids.map((id) => (
            <li key={id}>
              <label className="qq-check">
                <input type="checkbox" name={name} value={id} checked={chosen.includes(id)} onChange={(e) => toggle(id, e.target.checked)} />
                <span>{groupLabel(groups, id)}</span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {curator && (
        <div className="doc-actions">
          <label>
            <span className="small">{t("documents.audience.addId")}</span>{" "}
            <input type="text" value={typed} maxLength={MAX_GROUP_ID} onChange={(e) => setTyped(e.target.value)} />
          </label>
          <button type="button" className="btn btn-secondary btn-sm" onClick={add}>
            {t("documents.audience.add")}
          </button>
        </div>
      )}
    </fieldset>
  );
}

/**
 * A document's audience on the documents page: who may find it, and, for its uploader or a
 * curator, a way to change that (PUT /v1/documents/{id}/audience). The change applies from the
 * next search; the service writes the audit event and has the last word on who may.
 */
export function DocumentAudience({ doc, groups, onChanged }: { doc: Doc; groups: Group[] | null; onChanged: () => void }) {
  const { t } = useTranslation();
  const { knowledge, hasRole, user } = useAuth();
  const [editing, setEditing] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const known = groups ?? [];
  const audience = doc.audience ?? [];
  const mayChange = hasRole("content_owner", "admin") || (hasRole("instructor") && doc.created_by === user?.sub);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await knowledge(`/v1/documents/${doc.id}/audience`, { method: "PUT", body: JSON.stringify({ group_ids: chosen }) });
      setEditing(false);
      setSaved(true);
      onChanged();
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.body?.code : undefined;
      setError((code && t(`documents.audience.errors.${code}`, { defaultValue: "" })) || t("documents.audience.errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <p className="small">
        <span className="badge">{audience.length === 0 ? t("documents.audience.open") : t("documents.audience.restricted", { count: audience.length })}</span>{" "}
        {audience.length > 0 && <span>{audience.map((id) => groupLabel(known, id)).join(", ")}</span>}
      </p>
      {mayChange && !editing && (
        <div className="doc-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              setChosen([...audience].sort());
              setSaved(false);
              setError(null);
              setEditing(true);
            }}
          >
            {t("documents.audience.change")}
          </button>
        </div>
      )}
      {editing && (
        <div className="stack">
          <AudienceChoice groups={known} chosen={chosen} onChange={setChosen} disabled={busy} />
          {groups === null && <p className="muted small">{t("documents.audience.groupsError")}</p>}
          <div className="doc-actions">
            <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void save()}>
              {busy ? t("documents.audience.saving") : t("documents.audience.save")}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setEditing(false)}>
              {t("documents.audience.cancel")}
            </button>
          </div>
        </div>
      )}
      {error && (
        <span role="alert" className="error small">
          {error}
        </span>
      )}
      {saved && (
        <p role="status" className="notice">
          {t("documents.audience.saved")}
        </p>
      )}
    </div>
  );
}
