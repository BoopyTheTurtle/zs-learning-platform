// ANA-03, SEC-23 (#247): the gaps page shows refused topics and empty searches as counts, from
// the knowledge service's two operations. The service is faked.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import { routes } from "../routes";
import GapsPage from "./GapsPage";

const auth = vi.hoisted(() => ({ knowledge: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

const window_ = { since: "2026-11-01T00:00:00Z", until: "2026-12-01T00:00:00Z" };

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

describe("the gaps page", () => {
  it("ANA-03 lists refused topics with their reasons and empty searches as counts", async () => {
    auth.knowledge.mockImplementation(async (path: string) =>
      path === "/v1/gaps/refusals"
        ? {
            ...window_,
            total_answers: 9,
            total_refusals: 5,
            topics: [
              {
                topic: "kompas ziemelu",
                stems: ["kompas", "ziemelu"],
                refusals: 5,
                by_reason: [
                  { reason: "no_source", count: 4 },
                  { reason: "off_topic", count: 1 },
                ],
                not_helpful: 2,
                documents: [],
              },
            ],
          }
        : { ...window_, total_searches: 7, total_empty: 3, terms: [{ terms: ["kosmosa", "kugu"], searches: 3 }] },
    );
    render(<GapsPage />);
    const refusals = await screen.findByRole("region", { name: "Atteikumi pa tēmām" });
    const row = within(refusals).getByRole("row", { name: /kompas ziemelu/ });
    expect(within(row).getByText("Nav avota: 4, Ārpus tēmas: 1")).toBeTruthy();
    expect(within(refusals).getByText("5 atteikumi no 9 atbildēm")).toBeTruthy();
    const searches = screen.getByRole("region", { name: "Meklējumi bez rezultāta" });
    expect(within(searches).getByRole("row", { name: /kosmosa kugu/ })).toBeTruthy();
    expect(within(searches).getByText("3 meklējumi bez rezultāta no 7")).toBeTruthy();
    expect(auth.knowledge.mock.calls.map((c) => c[0]).sort()).toEqual(["/v1/gaps/empty-searches", "/v1/gaps/refusals"]);
  });

  it("ANA-03 says so when nothing is missing", async () => {
    auth.knowledge.mockResolvedValue({ ...window_, total_answers: 0, total_refusals: 0, total_searches: 0, total_empty: 0, topics: [], terms: [] });
    render(<GapsPage />);
    expect(await screen.findByText("Šajā periodā atteikumu nav.")).toBeTruthy();
    expect(screen.getByText("Šajā periodā tukšu meklējumu nav.")).toBeTruthy();
  });

  it("SEC-09 the page is for a content owner and an administrator only", () => {
    const route = routes.find((r) => r.path === "/gaps");
    expect(route?.roles).toEqual(["content_owner", "admin"]);
  });
});
