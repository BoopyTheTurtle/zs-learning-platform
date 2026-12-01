// The documents page (#238): every version with its status (DOC-05), and withdrawal of a published
// version through the current route, by its uploader or a content owner (DOC-08). The review path
// is gone: a version is published on upload (ADR-0016). The document service is faked.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { ApiError } from "../auth/api";
import type { Role } from "../auth/types";
import { routes } from "../routes";
import DocumentsPage from "./DocumentsPage";

const auth = vi.hoisted(() => ({
  knowledge: vi.fn(),
  get: vi.fn(),
  hasRole: vi.fn(),
  user: { sub: "instructor1", roles: ["instructor"], clearance: "internal" },
}));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

function version(id: string, documentId: string, n: number, status: string, by: string) {
  return { id, document_id: documentId, version_number: n, status, filename: `v${n}.pptx`, format: "pptx", size_bytes: 2_000_000, sha256: "0", language: "lv", page_count: 12, chunk_count: status === "published" ? 9 : 0, scanner: "mock", created_at: "2026-12-01T09:00:00Z", created_by: by };
}

let state: { versions: Record<string, ReturnType<typeof version>[]>; critical: Record<string, boolean>; audience: Record<string, string[]> };

function docs() {
  return [
    { id: "d-1", title: "Sardzes pamati", classification: "public", language: "lv", created_at: "", created_by: "instructor1", version_count: 2, latest_version: state.versions["d-1"][0], safety_critical: state.critical["d-1"], audience: state.audience["d-1"] },
    { id: "d-2", title: "Cits dokuments", classification: "internal", language: "lv", created_at: "", created_by: "instructor2", version_count: 1, latest_version: state.versions["d-2"][0], safety_critical: state.critical["d-2"], audience: state.audience["d-2"] },
  ];
}

function setUser(sub: string, ...roles: Role[]) {
  auth.user = { sub, roles, clearance: "internal" };
  auth.hasRole.mockImplementation((...wanted: Role[]) => wanted.some((r) => roles.includes(r)));
}

beforeEach(() => {
  setUser("instructor1", "instructor");
  state = {
    critical: { "d-1": true, "d-2": true },
    audience: { "d-1": [], "d-2": ["g-2"] },
    versions: {
      "d-1": [version("v-2", "d-1", 2, "published", "instructor1"), version("v-1", "d-1", 1, "superseded", "instructor1")],
      "d-2": [version("v-9", "d-2", 1, "published", "instructor2")],
    },
  };
  auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/v1/documents") return docs();
    const listed = path.match(/^\/v1\/documents\/([^/]+)\/versions$/);
    if (listed) return [...state.versions[listed[1]]];
    const withdrawn = path.match(/^\/v1\/versions\/([^/]+)\/withdraw$/);
    if (withdrawn && init?.method === "POST") {
      for (const key of Object.keys(state.versions)) {
        state.versions[key] = state.versions[key].map((v) => (v.id === withdrawn[1] ? { ...v, status: "withdrawn", chunk_count: 0 } : v));
      }
      return Object.values(state.versions).flat().find((v) => v.id === withdrawn[1]);
    }
    const audience = path.match(/^\/v1\/documents\/([^/]+)\/audience$/);
    if (audience && init?.method === "PUT") {
      state.audience[audience[1]] = (JSON.parse(String(init.body)) as { group_ids: string[] }).group_ids;
      return docs().find((d) => d.id === audience[1]);
    }
    const flag = path.match(/^\/v1\/documents\/([^/]+)\/safety-critical$/);
    if (flag && init?.method === "PUT") {
      state.critical[flag[1]] = (JSON.parse(String(init.body)) as { safety_critical: boolean }).safety_critical;
      return docs().find((d) => d.id === flag[1]);
    }
    throw new ApiError(404, "not found");
  });
  auth.get.mockImplementation(async (path: string) => {
    if (path === "/v1/groups") return GROUPS;
    throw new ApiError(404, "not found");
  });
});

const GROUPS = [
  { id: "g-1", label: "Grupa Alfa", member_role: "instructor" },
  { id: "g-2", label: "Grupa Bravo", member_role: "learner" },
];

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

function open() {
  render(
    <MemoryRouter>
      <DocumentsPage />
    </MemoryRouter>,
  );
}

async function versionsOf(user: ReturnType<typeof userEvent.setup>, title: string) {
  const card = (await screen.findByText(title)).closest("li")!;
  await user.click(within(card).getByRole("button", { name: "Rādīt versijas" }));
  await within(card).findByRole("table");
  return card;
}

function row(card: HTMLElement, versionNumber: number) {
  return within(card)
    .getAllByRole("row")
    .find((r) => within(r).queryAllByRole("cell")[0]?.textContent === String(versionNumber))!;
}

describe("documents and their versions (DOC-05)", () => {
  it("DOC-05 lists every version with its status, the current one published", async () => {
    const user = userEvent.setup();
    open();
    const card = await versionsOf(user, "Sardzes pamati");
    expect(within(row(card, 2)).getByText("Publicēts")).toBeTruthy();
    expect(within(row(card, 1)).getByText("Aizstāts")).toBeTruthy();
  });

  it("DOC-05 says a document publishes on upload and knows no review step", async () => {
    open();
    await screen.findByText("Sardzes pamati");
    expect(screen.getByText(/meklējams, tiklīdz tas ir augšupielādēts un pārbaudīts/)).toBeTruthy();
    expect(screen.queryByText(/pārskatīšan/i)).toBeNull();
    expect(routes.some((r) => r.path.startsWith("/documents/review"))).toBe(false);
    expect(i18n.exists("review.back")).toBe(false);
    expect(i18n.exists("nav.review")).toBe(false);
  });

  it("DOC-05 offers another try when the documents fail to load", async () => {
    const user = userEvent.setup();
    auth.knowledge.mockRejectedValueOnce(new ApiError(503, "down"));
    open();
    expect((await screen.findByRole("alert")).textContent).toMatch(/Dokumentus neizdevās ielādēt/);
    await user.click(screen.getByRole("button", { name: "Mēģināt vēlreiz" }));
    expect(await screen.findByText("Sardzes pamati")).toBeTruthy();
  });
});

describe("the coverage of a version (DOC-10)", () => {
  it("DOC-10 shows each version's coverage and its warnings in the versions table", async () => {
    const user = userEvent.setup();
    state.versions["d-1"][0] = {
      ...state.versions["d-1"][0],
      coverage: { sections: 7, chars_extracted: 5000, chars_indexed: 4000, empty_pages: [3], warnings: ["shortfall", "empty_pages"] },
    } as ReturnType<typeof version>;
    open();
    const card = await versionsOf(user, "Sardzes pamati");
    const newest = within(row(card, 2));
    expect(newest.getByText(/atrastas 7 sadaļas/)).toBeTruthy();
    expect(newest.getAllByRole("alert")).toHaveLength(2);
    // The older version was stored before the count.
    expect(within(row(card, 1)).getByText(/Aptvērums nav saskaitīts/)).toBeTruthy();
  });
});

describe("withdrawing a published version (DOC-08)", () => {
  it("DOC-05 DOC-08 lets the uploader withdraw a published version through the current route", async () => {
    const user = userEvent.setup();
    open();
    const card = await versionsOf(user, "Sardzes pamati");
    // Only a published version can be withdrawn.
    expect(within(row(card, 1)).queryByRole("button", { name: "Atsaukt versiju" })).toBeNull();
    await user.click(within(row(card, 2)).getByRole("button", { name: "Atsaukt versiju" }));
    expect(within(card).getByText(/moduļi, kas to izmanto, zaudēs slaidus/)).toBeTruthy();
    expect(auth.knowledge).not.toHaveBeenCalledWith(expect.stringContaining("withdraw"), expect.anything());
    await user.click(within(card).getByRole("button", { name: "Jā, atsaukt" }));

    await waitFor(() => expect(auth.knowledge).toHaveBeenCalledWith("/v1/versions/v-2/withdraw", { method: "POST" }));
    expect(auth.knowledge.mock.calls.some(([path]) => String(path).includes("/revoke"))).toBe(false);
    expect(await within(card).findByText("2. versija ir atsaukta.")).toBeTruthy();
    await waitFor(() => expect(within(row(card, 2)).getByText("Atsaukts")).toBeTruthy());
    expect(within(row(card, 2)).queryByRole("button", { name: "Atsaukt versiju" })).toBeNull();
  });

  it("DOC-08 gives an instructor no withdraw button on a version someone else uploaded", async () => {
    const user = userEvent.setup();
    open();
    const card = await versionsOf(user, "Cits dokuments");
    expect(within(row(card, 1)).getByText("Publicēts")).toBeTruthy();
    expect(within(card).queryByRole("button", { name: "Atsaukt versiju" })).toBeNull();
  });

  it("DOC-08 lets a content owner withdraw any published version", async () => {
    const user = userEvent.setup();
    setUser("owner1", "content_owner");
    open();
    const card = await versionsOf(user, "Cits dokuments");
    await user.click(within(row(card, 1)).getByRole("button", { name: "Atsaukt versiju" }));
    await user.click(within(card).getByRole("button", { name: "Jā, atsaukt" }));
    await waitFor(() => expect(auth.knowledge).toHaveBeenCalledWith("/v1/versions/v-9/withdraw", { method: "POST" }));
  });

  it("DOC-08 backs out of a withdrawal without calling the service", async () => {
    const user = userEvent.setup();
    open();
    const card = await versionsOf(user, "Sardzes pamati");
    await user.click(within(row(card, 2)).getByRole("button", { name: "Atsaukt versiju" }));
    await user.click(within(card).getByRole("button", { name: "Atcelt" }));
    expect(within(row(card, 2)).getByRole("button", { name: "Atsaukt versiju" })).toBeTruthy();
    expect(auth.knowledge.mock.calls.some(([path]) => String(path).includes("/withdraw"))).toBe(false);
  });

  it("DOC-08 names the reason when the service refuses, and leaves the version as it was", async () => {
    const user = userEvent.setup();
    open();
    const card = await versionsOf(user, "Sardzes pamati");
    const real = auth.knowledge.getMockImplementation()!;
    auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/withdraw")) throw new ApiError(403, "Forbidden", { code: "role_not_permitted", detail: "Only the uploader or a curator may withdraw." });
      return real(path, init);
    });
    await user.click(within(row(card, 2)).getByRole("button", { name: "Atsaukt versiju" }));
    await user.click(within(card).getByRole("button", { name: "Jā, atsaukt" }));
    expect((await within(card).findByRole("alert")).textContent).toMatch(/augšupielādētājs vai satura atbildīgā persona/);
    expect(within(row(card, 2)).getByText("Publicēts")).toBeTruthy();

    auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/withdraw")) throw new ApiError(409, "Conflict", { code: "version_not_published", detail: "Only a published version can be withdrawn." });
      return real(path, init);
    });
    await user.click(within(card).getByRole("button", { name: "Jā, atsaukt" }));
    await waitFor(() => expect(within(card).getByRole("alert").textContent).toMatch(/Atsaukt var tikai publicētu versiju/));
  });
});

describe("the safety-critical switch (ADR-0011, #222)", () => {
  const PUT = (value: boolean) => ({ method: "PUT", body: JSON.stringify({ safety_critical: value }) });

  async function card(title: string) {
    return (await screen.findByText(title)).closest("li")!;
  }

  it("ADR-0011 shows every document as safety-critical until someone says otherwise", async () => {
    open();
    const own = await card("Sardzes pamati");
    expect((within(own).getByRole("switch", { name: "Drošībai kritisks saturs" }) as HTMLInputElement).checked).toBe(true);
    expect(within(own).getByText(/Atbildes no šī dokumenta ir tikai citāti/)).toBeTruthy();
  });

  it("ADR-0011 explains what turning the switch off allows, and changes nothing before the confirmation", async () => {
    const user = userEvent.setup();
    open();
    const own = await card("Sardzes pamati");
    await user.click(within(own).getByRole("switch"));
    const confirm = within(own).getByRole("group", { name: "Drošībai kritisks saturs" });
    expect(confirm.textContent).toMatch(/MI drīkst rakstīt īsu skaidrojumu saviem vārdiem/);
    expect(confirm.textContent).toMatch(/“deva” vai “operācija”/);
    expect(confirm.textContent).toMatch(/Neizslēdziet to medicīniskam saturam/);
    expect(auth.knowledge.mock.calls.some(([path]) => String(path).includes("safety-critical"))).toBe(false);

    await user.click(within(own).getByRole("button", { name: "Atcelt" }));
    expect((within(own).getByRole("switch") as HTMLInputElement).checked).toBe(true);
    expect(auth.knowledge.mock.calls.some(([path]) => String(path).includes("safety-critical"))).toBe(false);
  });

  it("ADR-0011 lets the uploader turn the switch off after the confirmation, and on again at once", async () => {
    const user = userEvent.setup();
    open();
    const own = await card("Sardzes pamati");
    await user.click(within(own).getByRole("switch"));
    await user.click(within(own).getByRole("button", { name: "Jā, nav drošībai kritisks" }));
    await waitFor(() => expect(auth.knowledge).toHaveBeenCalledWith("/v1/documents/d-1/safety-critical", PUT(false)));
    await waitFor(() => expect((within(own).getByRole("switch") as HTMLInputElement).checked).toBe(false));
    expect(within(own).getByRole("status").textContent).toMatch(/vairs nav atzīmēts kā drošībai kritisks/);

    // Back on is the safe direction: no question asked.
    await user.click(within(own).getByRole("switch"));
    await waitFor(() => expect(auth.knowledge).toHaveBeenCalledWith("/v1/documents/d-1/safety-critical", PUT(true)));
    await waitFor(() => expect((within(own).getByRole("switch") as HTMLInputElement).checked).toBe(true));
  });

  it("SEC-03 gives an instructor no switch on a document someone else uploaded, only its state", async () => {
    open();
    const other = await card("Cits dokuments");
    expect(within(other).queryByRole("switch")).toBeNull();
    expect(within(other).getByText("Drošībai kritisks")).toBeTruthy();
  });

  it("SEC-03 gives a content owner the switch on every document", async () => {
    const user = userEvent.setup();
    setUser("owner1", "content_owner");
    open();
    const other = await card("Cits dokuments");
    await user.click(within(other).getByRole("switch"));
    await user.click(within(other).getByRole("button", { name: "Jā, nav drošībai kritisks" }));
    await waitFor(() => expect(auth.knowledge).toHaveBeenCalledWith("/v1/documents/d-2/safety-critical", PUT(false)));
  });

  it("SEC-03 names the reason when the service refuses, and leaves the switch as it was", async () => {
    const user = userEvent.setup();
    open();
    const own = await card("Sardzes pamati");
    const real = auth.knowledge.getMockImplementation()!;
    auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/safety-critical")) throw new ApiError(403, "Forbidden", { code: "role_not_permitted", detail: "no" });
      return real(path, init);
    });
    await user.click(within(own).getByRole("switch"));
    await user.click(within(own).getByRole("button", { name: "Jā, nav drošībai kritisks" }));
    expect((await within(own).findByRole("alert")).textContent).toMatch(/augšupielādētājs vai satura atbildīgā persona/);
    expect((within(own).getByRole("switch") as HTMLInputElement).checked).toBe(true);
  });

  it("ADR-0011 says the same in English", async () => {
    const user = userEvent.setup();
    await i18n.changeLanguage("en");
    open();
    const own = await card("Sardzes pamati");
    await user.click(within(own).getByRole("switch", { name: "Safety-critical content" }));
    expect(within(own).getByRole("group", { name: "Safety-critical content" }).textContent).toMatch(/the AI may write a short explanation in its own words/);
  });
});

describe("the audience of a document (DOC-06, #252)", () => {
  async function card(title: string) {
    return (await screen.findByText(title)).closest("li")!;
  }

  it("DOC-06 shows who may find each document, with core's group labels", async () => {
    open();
    expect(within(await card("Sardzes pamati")).getByText("Pieejams visiem ar atbilstošu pielaidi")).toBeTruthy();
    const other = await card("Cits dokuments");
    expect(within(other).getByText("Tikai 1 grupai:")).toBeTruthy();
    expect(await within(other).findByText("Grupa Bravo")).toBeTruthy();
  });

  it("DOC-06 lets the uploader restrict their document to their groups, and the change shows", async () => {
    const user = userEvent.setup();
    open();
    const own = await card("Sardzes pamati");
    await user.click(within(own).getByRole("button", { name: "Mainīt auditoriju" }));
    await user.click(within(own).getByLabelText("Grupa Alfa"));
    await user.click(within(own).getByRole("button", { name: "Saglabāt auditoriju" }));
    await waitFor(() =>
      expect(auth.knowledge).toHaveBeenCalledWith("/v1/documents/d-1/audience", { method: "PUT", body: JSON.stringify({ group_ids: ["g-1"] }) }),
    );
    expect(within(own).getByRole("status").textContent).toMatch(/Auditorija saglabāta/);
    expect(await within(own).findByText("Grupa Alfa")).toBeTruthy();
    // An instructor names only their own groups: no field for a typed ID.
    expect(within(own).queryByLabelText("Pievienot grupu pēc tās ID")).toBeNull();
  });

  it("SEC-03 gives an instructor no audience button on a document someone else uploaded", async () => {
    open();
    const other = await card("Cits dokuments");
    expect(within(other).queryByRole("button", { name: "Mainīt auditoriju" })).toBeNull();
  });

  it("DOC-06 lets a content owner open a document to everyone, or add a group by its ID", async () => {
    const user = userEvent.setup();
    setUser("owner1", "content_owner");
    open();
    const other = await card("Cits dokuments");
    await user.click(within(other).getByRole("button", { name: "Mainīt auditoriju" }));
    await user.click(within(other).getByLabelText("Grupa Bravo"));
    await user.type(within(other).getByLabelText("Pievienot grupu pēc tās ID"), "g-far");
    await user.click(within(other).getByRole("button", { name: "Pievienot" }));
    expect((within(other).getByLabelText("g-far") as HTMLInputElement).checked).toBe(true);
    await user.click(within(other).getByRole("button", { name: "Saglabāt auditoriju" }));
    await waitFor(() =>
      expect(auth.knowledge).toHaveBeenCalledWith("/v1/documents/d-2/audience", { method: "PUT", body: JSON.stringify({ group_ids: ["g-far"] }) }),
    );
  });

  it("SEC-03 names the reason when the service refuses a group", async () => {
    const user = userEvent.setup();
    const knowledge = auth.knowledge.getMockImplementation()!;
    auth.knowledge.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.endsWith("/audience")) throw new ApiError(422, "not allowed", { code: "audience_group_not_allowed" });
      return knowledge(path, init);
    });
    open();
    const own = await card("Sardzes pamati");
    await user.click(within(own).getByRole("button", { name: "Mainīt auditoriju" }));
    await user.click(within(own).getByLabelText("Grupa Alfa"));
    await user.click(within(own).getByRole("button", { name: "Saglabāt auditoriju" }));
    expect((await within(own).findByRole("alert")).textContent).toBe("Dokumentu drīkst ierobežot tikai savām grupām.");
    expect(state.audience["d-1"]).toEqual([]);
  });
});
