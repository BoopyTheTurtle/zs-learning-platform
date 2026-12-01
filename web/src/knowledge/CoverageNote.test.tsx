// The coverage a version shows (DOC-10, #312): sections, characters extracted and indexed, the
// pages without text, and a warning when the counts differ or a page is empty.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import i18n from "../i18n";
import CoverageNote from "./CoverageNote";
import type { Coverage } from "./types";

const clean: Coverage = { sections: 14, chars_extracted: 12000, chars_indexed: 12000, empty_pages: [], warnings: [] };

afterEach(async () => {
  cleanup();
  await i18n.changeLanguage("lv");
});

describe("the coverage of a version (DOC-10)", () => {
  it("DOC-10 shows the counts in Latvian and raises no warning when they agree", () => {
    render(<CoverageNote coverage={clean} />);
    expect(screen.getByText(/atrastas 14 sadaļas/)).toBeTruthy();
    expect(screen.getByText(/iegūtas .*12.*000 rakstzīmes, indeksētas/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("DOC-10 shows the counts in English", async () => {
    await i18n.changeLanguage("en");
    render(<CoverageNote coverage={clean} />);
    expect(screen.getByText(/14 sections found/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("DOC-10 warns of a shortfall with the missing characters", () => {
    render(<CoverageNote coverage={{ ...clean, chars_indexed: 9000, warnings: ["shortfall"] }} />);
    expect((screen.getByRole("alert").textContent ?? "").replace(/\s/g, " ")).toMatch(/trūkst .*3.*000 no .*12.*000/);
  });

  it("DOC-10 names the pages without text, in the right Latvian number form", () => {
    render(<CoverageNote coverage={{ ...clean, empty_pages: [2, 5], warnings: ["empty_pages"] }} />);
    expect(screen.getByRole("alert").textContent).toMatch(/2 lapas bez teksta \(lapas 2, 5\)/);
    cleanup();
    render(<CoverageNote coverage={{ ...clean, empty_pages: [3], warnings: ["empty_pages"] }} />);
    expect(screen.getByRole("alert").textContent).toMatch(/1 lapa bez teksta \(lapa 3\)/);
  });

  it("DOC-10 names the pages without text in English", async () => {
    await i18n.changeLanguage("en");
    render(<CoverageNote coverage={{ ...clean, empty_pages: [2, 5], warnings: ["empty_pages"] }} />);
    expect(screen.getByRole("alert").textContent).toMatch(/2 pages have no text \(pages 2, 5\)/);
  });

  it("DOC-10 says so when a version from before the count has none", () => {
    render(<CoverageNote coverage={null} />);
    expect(screen.getByText(/Aptvērums nav saskaitīts/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
