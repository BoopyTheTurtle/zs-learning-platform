import { useEffect, useState } from "react";
import { addLesson, approve, discard, saveDraft, useContent, type StoredLesson } from "../courseStore";
import type { Lesson } from "../data/course";
import { DeskHead } from "./DeskShell";

const fmt = (d: string) => d.split("-").reverse().join(".");
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T;

function statusOf(l: StoredLesson): { label: string; cls: string } {
  if (!l.published) return { label: "Jauna · nav publicēta", cls: "badge-warn" };
  if (l.draft) return { label: `v${l.version} · ir melnraksts`, cls: "badge-warn" };
  return { label: `Publicēta v${l.version}`, cls: "badge-ok" };
}

/** Course content: edit lessons and their test questions, approve drafts, and read the change history. */
export default function ContentEditor() {
  const content = useContent();
  const [sel, setSel] = useState(content.modules[0].lessons[0].id);
  const stored = content.modules.flatMap((m) => m.lessons).find((l) => l.id === sel)!;
  const pending = content.modules.flatMap((m) => m.lessons).filter((l) => l.draft).length;

  return (
    <>
      <DeskHead
        title="Mācību saturs"
        sub="Kursanti redz tikai publicēto versiju. Labojums kļūst par melnrakstu un nonāk pie kursantiem tikai pēc apstiprināšanas."
        right={pending ? <span className="badge badge-warn">{pending} gaida apstiprinājumu</span> : undefined}
      />
      <div className="editor-grid">
        <nav className="panel-box editor-nav" aria-label="Moduļi un nodarbības">
          {content.modules.map((m) => (
            <div key={m.n} className="stack" style={{ gap: "0.25rem" }}>
              <span className="eyebrow">{m.n}. modulis</span>
              <strong style={{ fontWeight: 500 }}>{m.title}</strong>
              {m.lessons.map((l) => {
                const st = statusOf(l);
                return (
                  <button key={l.id} type="button" className={`editor-item${l.id === sel ? " on" : ""}`} onClick={() => setSel(l.id)}>
                    <span className="mono faint">{l.id}</span>
                    <span className="grow">{(l.draft ?? l.published)?.title}</span>
                    <span className={`badge ${st.cls}`}>{st.label}</span>
                  </button>
                );
              })}
              <button type="button" className="editor-add" onClick={() => setSel(addLesson(m.n))}>
                + Pievienot nodarbību
              </button>
            </div>
          ))}
        </nav>
        <LessonEditor key={`${sel}-${stored.version}-${stored.draft ? "d" : "p"}`} stored={stored} history={content.history.filter((h) => h.lessonId === sel)} />
      </div>
    </>
  );
}

function LessonEditor({ stored, history }: { stored: StoredLesson; history: ReturnType<typeof useContent>["history"] }) {
  const base = stored.draft ?? stored.published!;
  const [l, setL] = useState<Lesson>(() => clone(base));
  const [comment, setComment] = useState("");
  const dirty = JSON.stringify(l) !== JSON.stringify(base);
  useEffect(() => setComment(""), [stored]);

  const set = (patch: Partial<Lesson>) => setL({ ...l, ...patch });
  const setSec = (i: number, patch: Partial<Lesson["secs"][number]>) => set({ secs: l.secs.map((s, k) => (k === i ? { ...s, ...patch } : s)) });
  const setQ = (i: number, patch: Partial<Lesson["qs"][number]>) => set({ qs: l.qs.map((q, k) => (k === i ? { ...q, ...patch } : q)) });

  return (
    <div className="stack-lg" style={{ minWidth: 0 }}>
      <section className="panel-box">
        <div className="row-between wrap">
          <h2>
            {stored.id} {l.title}
          </h2>
          <span className="small muted">
            {stored.published ? `Kursanti redz v${stored.version}` : "Kursanti šo vēl neredz"}
            {stored.draft && " · melnraksts saglabāts"}
          </span>
        </div>
        <label className="field">
          Nosaukums
          <input value={l.title} onChange={(e) => set({ title: e.target.value })} />
        </label>
        <label className="field">
          Galvenā doma
          <input value={l.key} onChange={(e) => set({ key: e.target.value })} />
        </label>
      </section>

      <section className="panel-box">
        <h2>Sadaļas</h2>
        {l.secs.map((s, i) => (
          <div key={i} className="edit-block">
            <div className="row-between">
              <span className="eyebrow">Sadaļa {i + 1}</span>
              <button type="button" className="link-danger" onClick={() => set({ secs: l.secs.filter((_, k) => k !== i) })}>
                Dzēst
              </button>
            </div>
            <input value={s.h} onChange={(e) => setSec(i, { h: e.target.value })} aria-label="Sadaļas virsraksts" />
            <textarea value={s.p ?? ""} rows={3} onChange={(e) => setSec(i, { p: e.target.value })} aria-label="Teksts" />
            {s.li && <textarea value={s.li.join("\n")} rows={3} onChange={(e) => setSec(i, { li: e.target.value.split("\n") })} aria-label="Saraksts, viens punkts rindā" />}
            <input value={s.slide} onChange={(e) => setSec(i, { slide: e.target.value })} placeholder="Avots, piem., 6. modulis, 19. slaids" aria-label="Avots" />
          </div>
        ))}
        <button type="button" className="editor-add" onClick={() => set({ secs: [...l.secs, { h: "Jauna sadaļa", slide: "", p: "" }] })}>
          + Pievienot sadaļu
        </button>
      </section>

      <section className="panel-box">
        <h2>Testa jautājumi · {l.qs.length}</h2>
        {l.qs.map((q, i) => (
          <div key={q.id} className="edit-block">
            <div className="row-between">
              <span className="eyebrow">Jautājums {i + 1}</span>
              <button type="button" className="link-danger" onClick={() => set({ qs: l.qs.filter((_, k) => k !== i) })}>
                Dzēst
              </button>
            </div>
            <input value={q.q} onChange={(e) => setQ(i, { q: e.target.value })} aria-label="Jautājums" />
            {q.o.map((o, k) => (
              <label key={k} className="option-row">
                <input type="radio" name={`a-${q.id}`} checked={q.a === k} onChange={() => setQ(i, { a: k })} aria-label={`Pareizā atbilde ${String.fromCharCode(65 + k)}`} />
                <input value={o} onChange={(e) => setQ(i, { o: q.o.map((x, j) => (j === k ? e.target.value : x)) })} aria-label={`Atbilde ${String.fromCharCode(65 + k)}`} />
              </label>
            ))}
            <span className="tiny faint">Atzīmē pareizo atbildi.</span>
          </div>
        ))}
        <button type="button" className="editor-add" onClick={() => set({ qs: [...l.qs, { id: `${stored.id}-n${Date.now()}`, sec: 0, q: "Jauns jautājums", o: ["", "", ""], a: 0 }] })}>
          + Pievienot jautājumu
        </button>
      </section>

      <section className="panel-box action-bar">
        <label className="field">
          Komentārs izmaiņām
          <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Kas mainīts un kāpēc, piem., avots: 6. modulis, 33. slaids" />
        </label>
        <div className="row wrap">
          <button type="button" className="btn btn-secondary" disabled={!dirty || !comment.trim()} onClick={() => saveDraft(stored.id, l, comment)}>
            Saglabāt melnrakstu
          </button>
          <button type="button" className="btn btn-primary" disabled={!stored.draft || dirty} onClick={() => approve(stored.id, comment || "Apstiprināts")}>
            Apstiprināt un publicēt
          </button>
          {stored.draft && stored.published && (
            <button type="button" className="btn btn-ghost" onClick={() => discard(stored.id)}>
              Atmest melnrakstu
            </button>
          )}
        </div>
        <p className="tiny faint">
          {dirty ? "Ir nesaglabātas izmaiņas. Saglabā melnrakstu ar komentāru." : stored.draft ? "Melnraksts gatavs. Pēc apstiprināšanas kursanti redzēs jauno versiju." : "Nav izmaiņu."}
        </p>
      </section>

      <section className="panel-box">
        <h2>Izmaiņu vēsture</h2>
        <ol className="plain-list">
          {history.map((h) => (
            <li key={h.id}>
              <span className="grow">
                {h.action}
                {h.version ? ` · v${h.version}` : ""}
                {h.comment && <small>{h.comment}</small>}
                {h.summary.length > 0 && <small className="faint">{h.summary.join(" · ")}</small>}
              </span>
              <span className="tiny faint" style={{ textAlign: "right" }}>
                {fmt(h.date)}
                <br />
                {h.actor}
              </span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
