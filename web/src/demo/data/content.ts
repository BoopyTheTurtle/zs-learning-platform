import type { BaselineQuestion, MarchLetter, Module, Scenario, SlideRef, Topic } from "./types";

/*
 * Demo course content. Nothing here is written from memory: every answer key and quote comes from
 * an official LV TCCC module (2026) and names its slide, and the decisions mirror the draft
 * question bank in content/module-01/questions/1.4.yaml. All items stay `draft` until an
 * instructor approves them; the UI says so. Distractor options are illustrative.
 */

export const MODULES: Module[] = [
  { number: 1, title: "TCCC principi", short: "Principi", available: true, slides: 17, status: "draft" },
  { number: 2, title: "Medicīniskais ekipējums", short: "IFAK un ekipējums", available: true, slides: 12, status: "draft" },
  { number: 3, title: "Aprūpe ugunsdarbības zonā (CUF)", short: "CUF", available: true, slides: 28, status: "draft" },
  { number: 4, title: "Taktiskās lauka aprūpes (TFC) principi", short: "TFC", available: true, slides: 14, status: "draft" },
  { number: 5, title: "5. modulis", short: "Nav saņemts", available: false, slides: 0, status: "draft" },
  { number: 6, title: "Dzīvībai bīstamas asiņošanas apturēšana", short: "Asiņošana", available: true, slides: 40, status: "draft" },
  { number: 7, title: "Elpceļu caurlaidības nodrošināšana", short: "Elpceļi", available: true, slides: 13, status: "draft" },
  { number: 8, title: "Elpošanas novērtēšana un nodrošināšana", short: "Elpošana", available: true, slides: 20, status: "draft" },
];

export function moduleOf(n: number): Module {
  return MODULES.find((m) => m.number === n) ?? MODULES[0];
}

export function refLabel(ref: SlideRef): string {
  return `${ref.module}. modulis «${moduleOf(ref.module).title}», ${ref.slide}. slaids`;
}

export function refShort(ref: SlideRef): string {
  return `${ref.module}. modulis, ${ref.slide}. slaids`;
}

export const TOPICS: Topic[] = [
  { id: "principles", title: "TCCC posmi un rīcības plāns", phase: "visi", refs: [{ module: 1, slide: 10 }, { module: 1, slide: 11 }] },
  { id: "ifak", title: "IFAK un medicīniskais ekipējums", phase: "visi", refs: [{ module: 2, slide: 3 }, { module: 2, slide: 4 }] },
  { id: "cuf-fire", title: "Uguns pārspēks un aizsegs", phase: "CUF", refs: [{ module: 3, slide: 4 }, { module: 3, slide: 5 }] },
  { id: "cuf-tourniquet", title: "Žņaugs ugunsdarbības zonā", phase: "CUF", march: "M", refs: [{ module: 3, slide: 9 }, { module: 3, slide: 14 }, { module: 3, slide: 17 }] },
  { id: "cuf-airway", title: "Elpceļi ugunsdarbības zonā", phase: "CUF", march: "A", refs: [{ module: 8, slide: 9 }] },
  { id: "tfc-march", title: "MARCH PAWS secība", phase: "TFC", march: "M", refs: [{ module: 4, slide: 9 }, { module: 4, slide: 12 }] },
  { id: "hemorrhage", title: "Asiņošanas kontrole TFC posmā", phase: "TFC", march: "M", refs: [{ module: 6, slide: 17 }, { module: 6, slide: 20 }] },
  { id: "airway", title: "Elpceļu caurlaidība", phase: "TFC", march: "A", refs: [{ module: 7, slide: 4 }, { module: 7, slide: 7 }] },
  { id: "respiration", title: "Elpošanas novērtēšana", phase: "TFC", march: "R", refs: [{ module: 8, slide: 4 }, { module: 8, slide: 6 }] },
  { id: "tacevac-docs", title: "Cietušā karte un evakuācija", phase: "TACEVAC", refs: [{ module: 1, slide: 16 }, { module: 2, slide: 9 }] },
];

export function topicOf(id: string): Topic {
  return TOPICS.find((t) => t.id === id) ?? TOPICS[0];
}

export const PHASE_LABEL: Record<string, string> = {
  CUF: "Aprūpe ugunsdarbības zonā",
  TFC: "Taktiskā lauka aprūpe",
  TACEVAC: "Taktiskā evakuācija",
  visi: "Visi posmi",
};

export const SCENARIO: Scenario = {
  id: "forest-road",
  title: "Meža ceļš: ievainojums kājā",
  minutes: 5,
  intro:
    "Pēcpusdiena, mitrs mežs. Nodaļa pārvietojas pa meža ceļu, kad no koku līnijas atklāj uguni. Komandas biedrs krīt pāris metrus no tevis.",
  decisions: [
    {
      id: "d1",
      phase: "CUF",
      march: "M",
      topic: "cuf-fire",
      situation:
        "Komandas biedrs ir ievainots kājā ugunsdarbības laikā. Novērojama stipra asiņošana. Pretinieka uguns joprojām ir efektīva.",
      question: "Kā rīkosies vispirms?",
      options: [
        { id: "a", text: "Atbildu ar pretuguni un ieņemu aizsegu" },
        { id: "b", text: "Uzreiz skrienu pie cietušā" },
        { id: "c", text: "Atbrīvoju cietušā elpceļus" },
      ],
      sourceKey: "a",
      bankId: "q-1.4-01",
      quote: "Nekad nemēģini glābt cietušo līdz nav iegūts uguns pārspēks.",
      ref: { module: 3, slide: 4 },
      approvedExplanation: null,
      status: "draft",
    },
    {
      id: "d2",
      phase: "CUF",
      march: "M",
      topic: "cuf-tourniquet",
      situation:
        "Cietušais ir nokļuvis aizsegā, bet apšaude turpinās. Asiņošana no kājas ir dzīvībai bīstama.",
      question: "Kur uzliksi taktisko žņaugu?",
      options: [
        { id: "a", text: "Tieši uz brūces vietas" },
        { id: "b", text: "«Augstu un cieši» virs ievainojuma" },
        { id: "c", text: "Zem ievainojuma" },
      ],
      sourceKey: "b",
      bankId: "q-1.4-03",
      quote: "Ja asiņošana ir dzīvībai bīstama, taktisko žņaugu uzliec «augstu un cieši» virs ievainojuma.",
      ref: { module: 3, slide: 9 },
      approvedExplanation: null,
      status: "draft",
    },
    {
      id: "d3",
      phase: "CUF",
      march: "A",
      topic: "cuf-airway",
      situation: "Žņaugs ir uzlikts. Cietušais ir pie samaņas un runā. Jūs joprojām esat ugunsdarbības zonā.",
      question: "Vai tagad aprūpēsi elpceļus un elpošanu?",
      options: [
        { id: "a", text: "Jā, elpceļi vienmēr ir pirmie" },
        { id: "b", text: "Nē, ugunsdarbības zonā tos neaprūpē" },
      ],
      sourceKey: "b",
      bankId: "q-1.4-04",
      quote: "Ugunsdarbības zonā elpceļu un elpošanas traucējumus neaprūpē.",
      ref: { module: 8, slide: 9 },
      approvedExplanation: null,
      status: "draft",
    },
    {
      id: "d4",
      phase: "TFC",
      march: "M",
      topic: "tfc-march",
      situation:
        "Pretinieka uguns ir apspiesta, un jūs esat drošākā vietā. Sākas taktiskā lauka aprūpe.",
      question: "Ar ko sāksi cietušā novērtējumu pēc MARCH PAWS?",
      options: [
        { id: "a", text: "A — elpceļu caurlaidība" },
        { id: "b", text: "H — hipotermija / galvas traumas" },
        { id: "c", text: "M — masīva asiņošana" },
      ],
      sourceKey: "c",
      quote: "#1 Masīva (dzīvībai bīstama) asiņošana.",
      ref: { module: 4, slide: 12 },
      approvedExplanation: null,
      status: "draft",
    },
    {
      id: "d5",
      phase: "TACEVAC",
      topic: "tacevac-docs",
      situation: "Cietušo sagatavo evakuācijai. Drīz viņu nodos medicīnas personālam.",
      question: "Kas jāaizpilda pirms nodošanas?",
      options: [
        { id: "a", text: "Cietušā karte" },
        { id: "b", text: "Nekas, pietiek ar mutisku ziņojumu" },
        { id: "c", text: "Nekas, ja cietušais ir pie samaņas" },
      ],
      sourceKey: "a",
      quote:
        "Forma visu cietušā ievainojumu un cietušajam sniegtās palīdzības dokumentēšanai, kas tiek aizpildīta pirms cietušā evakuācijas.",
      ref: { module: 2, slide: 9 },
      approvedExplanation: null,
      status: "draft",
    },
  ],
};

export const BASELINE: BaselineQuestion[] = [
  {
    id: "b1",
    topic: "tfc-march",
    question: "Kas MARCH PAWS secībā ir pirmā prioritāte?",
    options: [
      { id: "a", text: "M — masīva asiņošana" },
      { id: "b", text: "A — elpceļu caurlaidība" },
      { id: "c", text: "R — elpošana" },
    ],
    sourceKey: "a",
    ref: { module: 4, slide: 9 },
  },
  {
    id: "b2",
    topic: "cuf-fire",
    question: "Biedrs ievainots, un jūs esat zem efektīvas uguns. Ko dari vispirms?",
    options: [
      { id: "a", text: "Skrienu pie cietušā" },
      { id: "b", text: "Atbildu ar pretuguni un ieņemu aizsegu" },
      { id: "c", text: "Pārsienu brūci" },
    ],
    sourceKey: "b",
    ref: { module: 3, slide: 4 },
  },
  {
    id: "b3",
    topic: "cuf-airway",
    question: "Vai ugunsdarbības zonā aprūpē elpceļu un elpošanas traucējumus?",
    options: [
      { id: "a", text: "Jā" },
      { id: "b", text: "Nē" },
    ],
    sourceKey: "b",
    ref: { module: 8, slide: 9 },
  },
  {
    id: "b4",
    topic: "ifak",
    question: "Ko apzīmē saīsinājums IFAK?",
    options: [
      { id: "a", text: "Vienības medicīnas soma" },
      { id: "b", text: "Evakuācijas pieprasījuma forma" },
      { id: "c", text: "Individuālais paplašinātās pirmās palīdzības komplekts" },
    ],
    sourceKey: "c",
    ref: { module: 2, slide: 3 },
  },
  {
    id: "b5",
    topic: "tacevac-docs",
    question: "Ko nozīmē «M» MIST ziņojumā?",
    options: [
      { id: "a", text: "Ievainojuma mehānisms" },
      { id: "b", text: "Medikamenti" },
      { id: "c", text: "Masīva asiņošana" },
    ],
    sourceKey: "a",
    ref: { module: 1, slide: 16 },
  },
];

/** MARCH PAWS as module 4, slide 9 lists it. */
export const MARCH_PAWS: { letter: MarchLetter; label: string; group: "MARCH" | "PAWS" }[] = [
  { letter: "M", label: "Masīva asiņošana", group: "MARCH" },
  { letter: "A", label: "Elpceļu caurlaidība", group: "MARCH" },
  { letter: "R", label: "Elpošana", group: "MARCH" },
  { letter: "C", label: "Cirkulācija", group: "MARCH" },
  { letter: "H", label: "Hipotermija / galvas traumas", group: "MARCH" },
  { letter: "P", label: "Atsāpināšana", group: "PAWS" },
  { letter: "A2", label: "Antibiotikas", group: "PAWS" },
  { letter: "W", label: "Vaļējas brūces", group: "PAWS" },
  { letter: "S", label: "Imobilizācija", group: "PAWS" },
];
export const MARCH_ORDER = ["M", "A", "R", "C", "H", "P", "A2", "W", "S"] as const;

export function letterText(letter: string): string {
  return letter === "A2" ? "A" : letter;
}

export const UNITS = ["1. kājnieku rota (demo)", "2. kājnieku rota (demo)", "Nodrošinājuma rota (demo)", "Cita vienība"];
export const ROLES = ["Strēlnieks", "Nodaļas komandieris", "Karavīrs glābējs (CLS)", "Cits"];
