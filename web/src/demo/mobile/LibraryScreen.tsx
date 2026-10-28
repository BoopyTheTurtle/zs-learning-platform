import { useState } from "react";
import { MARCH_PAWS, letterText, refLabel } from "../data/content";
import type { SlideRef } from "../data/types";
import { DraftBadge, Icon, SourceRef } from "../ui";
import { AppBar } from "./MobileShell";

type Item = "march" | "tourniquet" | "nineline" | "card";

const ITEMS: { id: Item; title: string; text: string }[] = [
  { id: "march", title: "MARCH PAWS", text: "Novērtēšanas un aprūpes secība" },
  { id: "tourniquet", title: "Taktiskais žņaugs", text: "Kur meklēt materiālu par žņaugu" },
  { id: "nineline", title: "9-Line MEDEVAC", text: "Mācību veidne evakuācijas pieprasījumam" },
  { id: "card", title: "Cietušā karte", text: "Mācību veidne un MIST struktūra" },
];

/**
 * Quick reference: training material only, never scenario text. Each card names its module and
 * slide. Where the source is outside modules 1–8 the card says so instead of filling it in.
 */
export default function LibraryScreen() {
  const [open, setOpen] = useState<Item | null>(null);
  const item = ITEMS.find((i) => i.id === open);

  if (item) {
    return (
      <>
        <AppBar title={item.title} back={undefined} action={<button type="button" className="icon-btn" aria-label="Aizvērt" onClick={() => setOpen(null)}><Icon name="close" /></button>} />
        <div className="phone-scroll stack-lg">
          <div className="row wrap">
            <span className="badge badge-ok">Mācību materiāls</span>
            <DraftBadge>LV teksts gaida apstiprinājumu</DraftBadge>
          </div>
          {open === "march" && <March />}
          {open === "tourniquet" && <Tourniquet />}
          {open === "nineline" && <NineLine />}
          {open === "card" && <CasualtyCard />}
        </div>
      </>
    );
  }

  return (
    <>
      <AppBar title="Rokasgrāmata" />
      <div className="phone-scroll stack-lg">
        <div className="card-quiet small">
          <strong>Tikai mācību materiāls.</strong> <span className="muted">Šeit nav scenāriju teksta. Katrai kartītei ir modulis un slaids. Pieejams arī bezsaistē.</span>
        </div>
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {ITEMS.map((i) => (
            <li key={i.id}>
              <button type="button" className="card card-link row-between" style={{ width: "100%", textAlign: "left" }} onClick={() => setOpen(i.id)}>
                <div className="stack" style={{ gap: "0.2rem" }}>
                  <strong>{i.title}</strong>
                  <span className="small muted">{i.text}</span>
                </div>
                <Icon name="arrow" size={18} />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}

function March() {
  return (
    <>
      {(["MARCH", "PAWS"] as const).map((group) => (
        <section key={group} className="stack" style={{ gap: "0.4rem" }}>
          <span className="eyebrow">{group === "MARCH" ? "Dzīvībai bīstamu situāciju novēršana" : "Pēc dzīvībai bīstamu situāciju novēršanas"}</span>
          {MARCH_PAWS.filter((m) => m.group === group).map((m) => (
            <div key={m.letter} className="card row" style={{ padding: "0.6rem 0.8rem" }}>
              <span
                style={{
                  display: "grid",
                  placeItems: "center",
                  width: 38,
                  height: 38,
                  borderRadius: 10,
                  background: m.letter === "M" ? "var(--red)" : group === "MARCH" ? "var(--olive)" : "var(--surface-3)",
                  fontWeight: 800,
                }}
              >
                {letterText(m.letter)}
              </span>
              <span>{m.label}</span>
              {m.letter === "M" && <span className="badge badge-crit">#1 prioritāte</span>}
            </div>
          ))}
        </section>
      ))}
      <SourceRef refs={[{ module: 4, slide: 9 }]} />
    </>
  );
}

const TOURNIQUET_SLIDES: { ref: SlideRef; title: string }[] = [
  { ref: { module: 3, slide: 9 }, title: "Žņaugs dzīvībai bīstamas asiņošanas apturēšanai" },
  { ref: { module: 3, slide: 14 }, title: "Tev jāzina, kur atrodas žņaugs" },
  { ref: { module: 3, slide: 17 }, title: "Žņauga uzlikšana ar vienu roku" },
  { ref: { module: 3, slide: 19 }, title: "Žņauga uzlikšana ar abām rokām" },
  { ref: { module: 6, slide: 17 }, title: "Taktiskie žņaugi" },
  { ref: { module: 6, slide: 20 }, title: "Žņauga efektivitātes pārbaude" },
  { ref: { module: 6, slide: 22 }, title: "Improvizēto žņaugu riski" },
];

function Tourniquet() {
  return (
    <>
      <SourceRef refs={[{ module: 3, slide: 9 }]} quote="Ja asiņošana ir dzīvībai bīstama, taktisko žņaugu uzliec «augstu un cieši» virs ievainojuma." />
      <div className="placeholder small">Instruktora apstiprināts kopsavilkums par žņaugu tiks parādīts šeit.</div>
      <section className="stack" style={{ gap: "0.4rem" }}>
        <span className="eyebrow">Slaidi par žņaugu</span>
        {TOURNIQUET_SLIDES.map((s) => (
          <div key={refLabel(s.ref)} className="card stack" style={{ padding: "0.6rem 0.8rem", gap: "0.15rem" }}>
            <span className="small">{s.title}</span>
            <span className="tiny faint">{refLabel(s.ref)}</span>
          </div>
        ))}
      </section>
    </>
  );
}

function NineLine() {
  return (
    <>
      <SourceRef refs={[{ module: 2, slide: 9 }]} quote="Ziņojuma formāts, kurā secīgi sniedz informāciju, lai izsauktu nepieciešamo evakuāciju." />
      <div className="placeholder small">
        Rindu saturs nav moduļos 1–8. Veidni aizpildīs, kad instruktors apstiprinās avotu (evakuācijas procedūru modulis).
      </div>
      <ol className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: "0.35rem" }}>
        {Array.from({ length: 9 }, (_, i) => (
          <li key={i} className="card row" style={{ padding: "0.55rem 0.8rem" }}>
            <strong style={{ width: 24, color: "var(--sand)" }}>{i + 1}.</strong>
            <span className="small faint">Gaida apstiprinātu saturu</span>
          </li>
        ))}
      </ol>
    </>
  );
}

const MIST = [
  { k: "M", label: "Ievainojuma mehānisms" },
  { k: "I", label: "Ievainojumi" },
  { k: "S", label: "Simptomi" },
  { k: "T", label: "Aprūpe" },
  { k: "A", label: "Cietušā vecums (Latvijā)" },
  { k: "T", label: "Ievainojuma laiks (Latvijā)" },
];

function CasualtyCard() {
  return (
    <>
      <SourceRef
        refs={[{ module: 2, slide: 9 }, { module: 1, slide: 16 }]}
        quote="Forma visu cietušā ievainojumu un cietušajam sniegtās palīdzības dokumentēšanai."
      />
      <section className="card stack">
        <div className="row-between">
          <span className="eyebrow">MIST + A, T · mācību veidne</span>
          <span className="badge badge-neutral">Nav oficiāls dokuments</span>
        </div>
        {MIST.map((f, i) => (
          <label key={i} className="stack small" style={{ gap: "0.25rem" }}>
            <span>
              <strong style={{ color: "var(--sand)" }}>{f.k}</strong> — {f.label}
            </span>
            <input placeholder="Treniņa ieraksts" />
          </label>
        ))}
        <span className="tiny faint">Ieraksti paliek tikai šajā ekrānā un netiek saglabāti.</span>
      </section>
    </>
  );
}
