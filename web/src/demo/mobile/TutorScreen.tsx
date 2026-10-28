import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { askAboutDecision, askAssistant, escalateQuestion } from "../api";
import { SCENARIO, refLabel } from "../data/content";
import type { Answer } from "../data/types";
import { Icon, SimBadge } from "../ui";
import { AppBar } from "./MobileShell";

interface Message {
  id: number;
  from: "user" | "ai";
  text: string;
  answer?: Answer;
  question?: string;
  escalated?: boolean;
}

const SUGGESTIONS = ["Kur jāuzliek žņaugs?", "Kāda ir MARCH PAWS secība?", "Vai zem uguns aprūpē elpceļus?", "Kāda morfija deva jādod?"];

/**
 * The AI tutor (UC2, AST-01/02/06). It answers only with quoted passages from the training
 * material and names each source; with no source it says so and offers a hand-over.
 */
export default function TutorScreen() {
  const [params] = useSearchParams();
  const decisionId = params.get("lemums");
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const started = useRef(false);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages, busy]);

  useEffect(() => {
    if (!decisionId || started.current) return;
    started.current = true;
    const d = SCENARIO.decisions.find((x) => x.id === decisionId);
    const key = d?.options.find((o) => o.id === d.sourceKey);
    if (!d || !key) return;
    void send(`Kāpēc materiālā pareizi ir «${key.text}»?`, () => askAboutDecision(d.id));
  }, [decisionId]);

  async function send(text: string, ask: () => Promise<Answer> = () => askAssistant(text)) {
    if (!text.trim() || busy) return;
    setMessages((m) => [...m, { id: Date.now(), from: "user", text }]);
    setInput("");
    setBusy(true);
    const answer = await ask();
    setMessages((m) => [...m, { id: Date.now() + 1, from: "ai", text: answer.text, answer, question: text }]);
    setBusy(false);
  }

  async function escalate(msg: Message) {
    if (!msg.question) return;
    await escalateQuestion(msg.question);
    setMessages((m) => m.map((x) => (x.id === msg.id ? { ...x, escalated: true } : x)));
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void send(input);
  }

  return (
    <>
      <AppBar title="AI instruktors" back={decisionId ? true : undefined} action={<SimBadge />} />
      <div className="phone-scroll stack">
        <div className="card-quiet stack" style={{ gap: "0.35rem" }}>
          <span className="small">
            <strong>Atbild tikai no mācību materiāla</strong> un vienmēr norāda avotu. Ja avota nav, to pasaka. Nemaina un neizdomā apstiprinātās
            atbildes, un neko neapstiprina.
          </span>
          <span className="tiny faint">Darbojas ar lokāli izvietotu latviešu valodas modeli vai līdzvērtīgu. Šajā prototipā atbildes ir simulētas.</span>
        </div>

        {messages.length === 0 && !busy && (
          <div className="stack" style={{ gap: "0.5rem" }}>
            <span className="eyebrow">Piemēri</span>
            <div className="row wrap">
              {SUGGESTIONS.map((s) => (
                <button key={s} type="button" className="chip" onClick={() => void send(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="chat" aria-live="polite">
          {messages.map((m) =>
            m.from === "user" ? (
              <div key={m.id} className="msg msg-user">
                {m.text}
              </div>
            ) : (
              <AiMessage key={m.id} m={m} onEscalate={() => void escalate(m)} />
            ),
          )}
          {busy && (
            <div className="msg msg-ai typing" aria-label="AI instruktors meklē avotos">
              <span />
              <span />
              <span />
            </div>
          )}
          <div ref={end} />
        </div>
      </div>
      <form className="composer" onSubmit={submit}>
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Jautā latviski…" aria-label="Jautājums AI instruktoram" />
        <button type="submit" className="btn btn-primary" disabled={!input.trim() || busy} aria-label="Sūtīt">
          <Icon name="send" size={18} />
        </button>
      </form>
    </>
  );
}

function AiMessage({ m, onEscalate }: { m: Message; onEscalate: () => void }) {
  const a = m.answer;
  return (
    <div className={`msg msg-ai stack${a?.refused ? " msg-refused" : ""}`} style={{ gap: "0.6rem" }}>
      {a?.refused && <span className="eyebrow" style={{ color: "var(--sand)" }}>{a.reason === "medic_level" ? "Ārpus CLS līmeņa" : "Avotos nav atrasts"}</span>}
      <span>{m.text}</span>
      {a?.quotes.map((q) => (
        <div key={q.text} className="source">
          <blockquote>«{q.text}»</blockquote>
          <span className="tiny muted">{refLabel(q.ref)}</span>
        </div>
      ))}
      {a && !a.refused && <span className="tiny faint">Avota teksts ir oficiālais modulis; LV formulējums gaida satura atbildīgās personas apstiprinājumu.</span>}
      {a &&
        (m.escalated ? (
          <span className="small row" style={{ color: "var(--olive-light)" }}>
            <Icon name="check" size={16} /> Nodots instruktoram. Atbilde parādīsies pēc pārskatīšanas.
          </span>
        ) : (
          <button type="button" className={a.refused ? "btn btn-secondary btn-sm" : "btn btn-ghost btn-sm"} style={{ justifySelf: "start" }} onClick={onEscalate}>
            {a.refused ? "Nodot jautājumu instruktoram" : "Neatbild uz jautājumu? Nodot instruktoram"}
          </button>
        ))}
    </div>
  );
}
