/**
 * Sample data for the search page, answered inside the browser (`npm run dev:mock`, or
 * VITE_MOCK_KNOWLEDGE=1). It stands in for the sign-in and the session renewal, `POST /v1/search`, the page list, the page
 * images, `POST /v1/answer`, the document list, a document's versions, an upload, and the
 * withdrawal of a version (its uploader, a content owner, or an administrator) of
 * contracts/knowledge.openapi.yaml until the services have them.
 * Everything else goes to the real services. Off by default and never part of a normal build.
 *
 * The documents are invented samples about ordinary duty matters, not course content. The mock
 * filters by the sample user's clearance the way the service does, so the clearance case can be seen.
 */
import type { Clearance, Role } from "../auth/types";
import type { AnswerResult, Doc, DocVersion, Passage, PageList, SearchResponse } from "../knowledge/types";

interface SamplePage {
  heading: string;
  text: string;
}

export interface SampleDoc {
  id: string;
  version: string;
  title: string;
  classification: Clearance;
  pages: SamplePage[];
}

export const DOCS: SampleDoc[] = [
  {
    id: "d1000000-0000-4000-8000-000000000001",
    version: "a1000000-0000-4000-8000-000000000001",
    title: "Paraugs: Dežūrdaļas darba kārtība",
    classification: "public",
    pages: [
      { heading: "Mērķis", text: "Šī kārtība nosaka, kā dežūrdaļa pieņem ziņojumus, reģistrē tos žurnālā un nodod tālāk atbildīgajai amatpersonai." },
      { heading: "Ziņojuma pieņemšana", text: "Dežūrants pieņem ziņojumu, pieraksta laiku, ziņotāja vārdu un īsu situācijas aprakstu. Ziņojumu atkārto ziņotājam, lai pārliecinātos, ka tas saprasts pareizi." },
      { heading: "Reģistrēšana žurnālā", text: "Katru ziņojumu reģistrē dežūrdaļas žurnālā tajā pašā minūtē. Ieraksts nav labojams; kļūdu izlabo ar jaunu ierakstu un norādi uz iepriekšējo." },
      { heading: "Nodošana tālāk", text: "Steidzamus ziņojumus nodod atbildīgajai amatpersonai nekavējoties. Parastos ziņojumus nodod nākamajā plānotajā ziņojumu sanāksmē." },
      { heading: "Maiņas nodošana", text: "Maiņu nodod klātienē. Iepriekšējais dežūrants pārskata žurnālu kopā ar nākamo un parakstās par nodošanu." },
      { heading: "Sakaru pārbaude", text: "Sakarus ar apakšvienībām pārbauda katras maiņas sākumā un beigās. Neizdevušos pārbaudi atkārto un reģistrē žurnālā." },
    ],
  },
  {
    id: "d1000000-0000-4000-8000-000000000002",
    version: "a1000000-0000-4000-8000-000000000002",
    title: "Paraugs: Radiosakaru pamati",
    classification: "internal",
    pages: [
      { heading: "Ievads", text: "Radiosakaros runā īsi un skaidri. Pirms ziņojuma noskaidro, vai kanāls ir brīvs, un nosauc savu izsaukuma zīmi." },
      { heading: "Izsaukuma zīmes", text: "Katram postenim ir sava izsaukuma zīme. Zīmi nemaina maiņas laikā. Ja zīme nav zināma, sauc posteni pēc nosaukuma un lūdz atbildēt." },
      { heading: "Ziņojuma uzbūve", text: "Ziņojumu veido četras daļas: kam, no kā, kas noticis, ko lūdz. Pēc ziņojuma gaida apstiprinājumu. Bez apstiprinājuma ziņojumu atkārto." },
      { heading: "Traucējumi", text: "Ja sakari traucēti, maina vietu vai pārslēdzas uz rezerves kanālu. Par traucējumiem ziņo dežūrdaļai pēc sakaru atjaunošanas." },
    ],
  },
  {
    id: "d1000000-0000-4000-8000-000000000003",
    version: "a1000000-0000-4000-8000-000000000003",
    title: "Paraugs: Nometnes uzbūves plāns",
    classification: "restricted",
    pages: [
      { heading: "Izvietojums", text: "Plāns apraksta nometnes izvietojumu, posteņu atrašanās vietas un sakaru punktus. Šis paraugs ir ierobežotas pieejamības." },
      { heading: "Posteņi", text: "Posteņus izvieto tā, lai katrs redz kaimiņa posteni. Posteņu sakaru pārbaude notiek reizi stundā." },
    ],
  },
  // Two more public documents, so the sample course of mock/core.ts has slides a learner may read.
  {
    id: "d1000000-0000-4000-8000-000000000004",
    version: "a1000000-0000-4000-8000-000000000004",
    title: "Paraugs: Sardzes dienesta pamati",
    classification: "public",
    pages: [
      { heading: "Sardzes uzdevums", text: "Sardze apsargā objektu un neielaiž nepiederošas personas. Sardzes vadītājs pirms maiņas pārbauda, vai sargi zina savus uzdevumus." },
      { heading: "Posteņa pieņemšana", text: "Posteni pieņem klātienē. Sargs pārbauda inventāru, sakarus un žurnālu, un ar parakstu apliecina pieņemšanu." },
      { heading: "Rīcība trauksmes gadījumā", text: "Trauksmes gadījumā sargs ziņo dežūrdaļai, nosauc vietu un notikuma raksturu un gaida tālākos norādījumus." },
    ],
  },
  {
    id: "d1000000-0000-4000-8000-000000000005",
    version: "a1000000-0000-4000-8000-000000000005",
    title: "Paraugs: Orientēšanās vietā",
    classification: "public",
    pages: [
      { heading: "Kartes lasīšana", text: "Karti pagriež tā, lai ziemeļu virziens sakristu ar kompasa bultiņu. Mērogs parāda, cik reāli metru ietilpst vienā centimetrā." },
      { heading: "Azimuts", text: "Azimuts ir leņķis no ziemeļiem līdz virzienam uz mērķi. To mēra pulksteņrādītāja virzienā grādos." },
      { heading: "Attāluma mērīšana", text: "Attālumu mēra pēc kartes mēroga vai pēc soļiem. Soļu skaitu pārrēķina metros, ņemot vērā savu soļa garumu." },
    ],
  },
];

/** Clearance by sample account; the sign-in name picks the role. */
const ACCOUNTS: Record<string, { roles: Role[]; clearance: Clearance }> = {
  learner: { roles: ["learner"], clearance: "public" },
  instructor: { roles: ["instructor"], clearance: "internal" },
  owner: { roles: ["content_owner"], clearance: "internal" },
  admin: { roles: ["admin"], clearance: "restricted" },
};
const RANK: Record<Clearance, number> = { public: 0, internal: 1, restricted: 2 };

function account(name: string) {
  const key = Object.keys(ACCOUNTS).find((k) => name.startsWith(k)) ?? "learner";
  return { ...ACCOUNTS[key], sub: `mock-${name}` };
}

function bearer(init?: RequestInit): string {
  return new Headers(init?.headers).get("Authorization")?.replace(/^Bearer /, "") ?? "learner1";
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function notFound(): Response {
  return json({ detail: { code: "not_found", message: "not found" } }, 404);
}

function escapeXml(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function wrap(text: string, width: number): string[] {
  const lines: string[] = [];
  let line = "";
  for (const word of text.split(" ")) {
    if ((line + " " + word).trim().length > width) {
      lines.push(line);
      line = word;
    } else {
      line = (line + " " + word).trim();
    }
  }
  return line ? [...lines, line] : lines;
}

/** A slide-shaped picture of a sample page. The real service sends a PNG; any image type shows. */
function pageImage(doc: SampleDoc, n: number): Response {
  const page = doc.pages[n - 1];
  const body = wrap(page.text, 52)
    .map((line, i) => `<text x="60" y="${230 + i * 44}" font-size="30">${escapeXml(line)}</text>`)
    .join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540" viewBox="0 0 960 540" font-family="Segoe UI, Arial, sans-serif">
<rect width="960" height="540" fill="#f6f3ea"/><rect width="960" height="14" fill="#1d3a2b"/>
<text x="60" y="80" font-size="22" fill="#566052">${escapeXml(doc.title)}</text>
<text x="60" y="160" font-size="46" font-weight="700" fill="#141c16">${escapeXml(page.heading)}</text>
<g fill="#141c16">${body}</g>
<text x="900" y="510" font-size="22" text-anchor="end" fill="#566052">${n} / ${doc.pages.length}</text></svg>`;
  return new Response(svg, { status: 200, headers: { "Content-Type": "image/svg+xml" } });
}

/** Query terms the way a keyword search would see them, with a Latvian stem so endings differ. */
function terms(query: string): string[] {
  return (query.toLowerCase().match(/\p{L}+/gu) ?? [])
    .filter((w) => w.length >= 3)
    .map((w) => (w.length >= 6 ? w.slice(0, -2) : w));
}

function visibleDocs(clearance: Clearance): SampleDoc[] {
  return DOCS.filter((d) => RANK[d.classification] <= RANK[clearance]);
}

/** A withdrawn version leaves search and answers at once (DOC-07). */
function searchableDocs(clearance: Clearance): SampleDoc[] {
  return visibleDocs(clearance).filter((d) => !withdrawn.has(d.version));
}

/** Who uploaded a sample document made in the browser, and versions withdrawn there. */
const uploaders = new Map<string, string>();
export const withdrawn = new Set<string>();
/** Documents someone marked not safety-critical; every other one is, as in the service (ADR-0011). */
const notCritical = new Set<string>();

function versionOf(doc: SampleDoc): DocVersion {
  const gone = withdrawn.has(doc.version);
  return {
    id: doc.version,
    document_id: doc.id,
    version_number: 1,
    status: gone ? "withdrawn" : "published",
    filename: `${doc.title.replace(/^Paraugs: /, "").toLowerCase().replace(/\s+/g, "-")}.pptx`,
    format: "pptx",
    size_bytes: 180_000 * doc.pages.length,
    sha256: doc.version.replace(/-/g, "").padEnd(64, "0"),
    language: "lv",
    page_count: doc.pages.length,
    chunk_count: gone ? 0 : doc.pages.length,
    scanner: "mock",
    created_at: "2026-10-28T09:00:00Z",
    created_by: uploaders.get(doc.id) ?? "mock-owner1",
    approved_at: "2026-10-28T09:00:00Z",
    approved_by: uploaders.get(doc.id) ?? "mock-owner1",
    revoked_at: gone ? "2026-12-01T09:00:00Z" : null,
    revoked_by: null,
    rejected_at: null,
    rejected_by: null,
    reject_reason: null,
    coverage: { sections: doc.pages.length, chars_extracted: 900 * doc.pages.length, chars_indexed: 900 * doc.pages.length, empty_pages: [], warnings: [] },
  };
}

function docOf(doc: SampleDoc): Doc {
  const latest = versionOf(doc);
  return {
    id: doc.id,
    title: doc.title,
    classification: doc.classification,
    safety_critical: !notCritical.has(doc.id),
    language: "lv",
    created_at: latest.created_at,
    created_by: latest.created_by,
    version_count: 1,
    latest_version: latest,
  };
}

/**
 * A sample upload: the mock reads no file. It files a two-slide document under the title given, so
 * the path from an upload to a course can be walked. A reload forgets it.
 */
function uploadSample(form: FormData, sub: string, clearance: Clearance): Response {
  const title = String(form.get("title") ?? "").trim();
  const classification = String(form.get("classification") ?? "internal") as Clearance;
  if (!title) return json({ detail: { code: "title_required", message: "title is required" } }, 422);
  if (!(classification in RANK)) return json({ detail: { code: "classification_invalid", message: "unknown classification" } }, 422);
  if (RANK[classification] > RANK[clearance]) {
    return json({ detail: { code: "classification_above_clearance", message: "classification above clearance" } }, 403);
  }
  const n = String(DOCS.length + 1).padStart(12, "0");
  const doc: SampleDoc = {
    id: `d1000000-0000-4000-8000-${n}`,
    version: `a1000000-0000-4000-8000-${n}`,
    title,
    classification,
    pages: [
      { heading: title, text: "Parauga augšupielāde: lietotne datni nelasa, tāpēc šis slaids ir izdomāts." },
      { heading: "Otrais slaids", text: "Īstā vidē šeit būtu augšupielādētā dokumenta otrā lapa." },
    ],
  };
  DOCS.push(doc);
  uploaders.set(doc.id, sub);
  return json({ document: docOf(doc), version: versionOf(doc) }, 201);
}

function search(query: string, clearance: Clearance, topK: number): SearchResponse {
  const stems = terms(query);
  const scored: Passage[] = [];
  for (const doc of searchableDocs(clearance)) {
    doc.pages.forEach((page, i) => {
      const hay = `${page.heading} ${page.text}`.toLowerCase();
      const hits = stems.filter((s) => hay.includes(s)).length;
      if (hits === 0) return;
      const n = i + 1;
      scored.push({
        chunk_id: `c-${doc.id.slice(-2)}-${n}`,
        document_id: doc.id,
        document_title: doc.title,
        version_id: doc.version,
        version_number: 1,
        classification: doc.classification,
        page: n,
        page_start: n,
        page_end: n,
        snippet: page.text,
        page_image_url: `/v1/versions/${doc.version}/pages/${n}/image`,
        heading_path: [page.heading],
        text: page.text,
        score: hits / (stems.length || 1),
        dense_similarity: null,
        keyword_match: true,
      });
    });
  }
  scored.sort((a, b) => b.score - a.score);
  return { query, mode: "keyword", results: scored.slice(0, topK) };
}

function answer(question: string, clearance: Clearance): AnswerResult {
  const ai = { locality: "local" as const, showcase: false };
  const hits = search(question, clearance, 2).results;
  // As in the service: the medic-level refusal applies when a passage found is safety-critical,
  // and the answer is an explanation only when none is. The sample "explanation" repeats the
  // first sentence of each quote; no model runs here.
  const critical = hits.some((h) => !notCritical.has(h.document_id));
  if (critical && /ārst|medic|brūc|asinos/i.test(question)) {
    return {
      status: "refused",
      mode: "quotes",
      answer: null,
      explanation: [],
      citations: [],
      refusal: { reason: "medic_level", message: "Uz medicīnas jautājumiem asistents neatbild. Sekojiet apstiprinātajam kursa saturam.", pointer: null },
      ai,
    };
  }
  if (hits.length === 0) {
    return {
      status: "refused",
      mode: "quotes",
      answer: null,
      explanation: [],
      citations: [],
      refusal: { reason: "no_source", message: "Apstiprinātajos avotos nav atbilstošas informācijas, tāpēc atbilde netiek sniegta.", pointer: null },
      ai,
    };
  }
  return {
    status: "answered",
    mode: critical ? "quotes" : "explanation",
    answer: hits.map((_, i) => `[${i + 1}]`).join(" "),
    explanation: critical ? [] : hits.map((h, i) => ({ text: h.text.split(/(?<=\.)\s/)[0], markers: [i + 1] })),
    citations: hits.map((h, i) => ({
      marker: i + 1,
      quote: h.text,
      chunk_id: h.chunk_id,
      document_id: h.document_id,
      document_title: h.document_title,
      version_id: h.version_id,
      version_number: h.version_number,
      page: h.page,
      page_image_url: h.page_image_url,
      page_start: h.page,
      page_end: h.page,
      heading_path: h.heading_path,
    })),
    refusal: null,
    ai,
  };
}

function route(path: string, init: RequestInit | undefined): Response | null {
  const who = account(bearer(init));
  if (path === "/api/core/v1/auth/login") {
    const { username } = JSON.parse(String(init?.body ?? "{}")) as { username: string };
    return json({ access_token: username || "learner1", expires_in: 3600 });
  }
  // Session renewal: the sample token is the sign-in name, so the same token comes back. Like core,
  // the mock refuses a renewal without a token.
  if (path === "/api/core/v1/auth/refresh") {
    if (!new Headers(init?.headers).has("Authorization")) return json({ detail: "invalid token" }, 401);
    return json({ access_token: bearer(init), expires_in: 3600 });
  }
  if (path === "/api/core/v1/me") return json({ sub: who.sub, roles: who.roles, clearance: who.clearance });
  if (path === "/api/core/v1/ai/status") return json({ enabled: true });
  if (path === "/api/knowledge/v1/search") {
    const body = JSON.parse(String(init?.body ?? "{}")) as { query: string; top_k?: number };
    if (/^\s*(zzz|kļūda)/i.test(body.query)) return json({ detail: "mock failure" }, 500);
    return json(search(body.query, who.clearance, body.top_k ?? 5));
  }
  if (path === "/api/knowledge/v1/answer") {
    const body = JSON.parse(String(init?.body ?? "{}")) as { question: string };
    return json({ ...answer(body.question, who.clearance), answer_id: crypto.randomUUID() });
  }
  if (/^\/api\/knowledge\/v1\/answers\/[^/]+\/rating$/.test(path)) return json(JSON.parse(String(init?.body ?? "{}")), 201);
  const method = (init?.method ?? "GET").toUpperCase();
  const staff = who.roles.some((r) => r !== "learner");
  if (path === "/api/knowledge/v1/documents") {
    if (!staff) return json({ detail: { code: "role_not_permitted", message: "role not permitted" } }, 403);
    if (method === "POST" && init?.body instanceof FormData) return uploadSample(init.body, who.sub, who.clearance);
    if (method === "GET") return json(visibleDocs(who.clearance).map(docOf));
  }
  const versions = path.match(/^\/api\/knowledge\/v1\/documents\/([^/]+)\/versions$/);
  if (versions && method === "GET") {
    const doc = staff ? visibleDocs(who.clearance).find((d) => d.id === versions[1]) : undefined;
    return doc ? json([versionOf(doc)]) : notFound();
  }
  const flag = path.match(/^\/api\/knowledge\/v1\/documents\/([^/]+)\/safety-critical$/);
  if (flag && method === "PUT") {
    const doc = staff ? visibleDocs(who.clearance).find((d) => d.id === flag[1]) : undefined;
    if (!staff) return json({ detail: { code: "role_not_permitted", message: "role not permitted" } }, 403);
    if (!doc) return json({ detail: { code: "document_not_found", message: "No such document." } }, 404);
    const curator = who.roles.includes("content_owner") || who.roles.includes("admin");
    if (!curator && (uploaders.get(doc.id) ?? "mock-owner1") !== who.sub) {
      return json({ detail: { code: "role_not_permitted", message: "Only the uploader or a curator may change this." } }, 403);
    }
    const { safety_critical } = JSON.parse(String(init?.body ?? "{}")) as { safety_critical?: unknown };
    if (typeof safety_critical !== "boolean") return json({ detail: "safety_critical must be a boolean" }, 422);
    if (safety_critical) notCritical.delete(doc.id);
    else notCritical.add(doc.id);
    return json(docOf(doc));
  }
  const withdrawal = path.match(/^\/api\/knowledge\/v1\/versions\/([^/]+)\/withdraw$/);
  if (withdrawal && method === "POST") {
    const doc = staff ? visibleDocs(who.clearance).find((d) => d.version === withdrawal[1]) : undefined;
    if (!doc) return json({ detail: { code: "version_not_found", message: "No such version." } }, 404);
    const curator = who.roles.includes("content_owner") || who.roles.includes("admin");
    if (!curator && uploaders.get(doc.id) !== who.sub) {
      return json({ detail: { code: "role_not_permitted", message: "Only the uploader or a curator may withdraw." } }, 403);
    }
    if (withdrawn.has(doc.version)) {
      return json({ detail: { code: "version_not_published", message: "Only a published version can be withdrawn." } }, 409);
    }
    withdrawn.add(doc.version);
    return json(versionOf(doc));
  }
  const pages = path.match(/^\/api\/knowledge\/v1\/versions\/([^/]+)\/pages(?:\/(\d+)\/image)?$/);
  if (pages) {
    const doc = visibleDocs(who.clearance).find((d) => d.version === pages[1] && !withdrawn.has(d.version));
    if (!doc) return notFound();
    if (pages[2] === undefined) {
      const list: PageList = {
        version_id: doc.version,
        document_id: doc.id,
        document_title: doc.title,
        page_count: doc.pages.length,
        pdf_url: `/v1/versions/${doc.version}/pdf`,
        pages: doc.pages.map((_, i) => ({ page: i + 1, image_url: `/v1/versions/${doc.version}/pages/${i + 1}/image` })),
      };
      return json(list);
    }
    const n = Number(pages[2]);
    return n >= 1 && n <= doc.pages.length ? pageImage(doc, n) : notFound();
  }
  return null;
}

export function installKnowledgeMock(): void {
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
    const path = url.startsWith("http") ? new URL(url).pathname : url.split("?")[0];
    const response = route(path, init);
    if (!response) return real(input, init);
    await new Promise((resolve) => setTimeout(resolve, path.endsWith("/image") ? 80 : 250));
    return response;
  };
  console.info("[mock] sample knowledge data is on: sign-in, search, pages, answers, the document list, and sample uploads are answered in the browser");
}
