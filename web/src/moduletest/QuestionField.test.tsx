// The box of a written answer (LRN-14, #232): it holds the configured number of characters, grows
// with the text, and shows a count.
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n";
import QuestionField from "./QuestionField";
import type { Entry, TestQuestion } from "./types";

function question(over: Partial<TestQuestion> = {}): TestQuestion {
  return { id: "q-1", version: 1, type: "free_text", text: "Ko darīt ar ugunskuru?", options: [], answer_max_chars: 6000, ...over };
}

function Harness({ q }: { q: TestQuestion }) {
  const [entry, setEntry] = useState<Entry | undefined>();
  return <QuestionField question={q} index={0} total={1} entry={entry} onChange={setEntry} />;
}

afterEach(async () => {
  cleanup();
  vi.restoreAllMocks();
  await i18n.changeLanguage("lv");
});

describe("QuestionField: a written answer", () => {
  it("LRN-14 holds the configured number of characters and says so", () => {
    render(<Harness q={question({ answer_max_chars: 250 })} />);
    const box = screen.getByRole("textbox", { name: "Jūsu atbilde" }) as HTMLTextAreaElement;
    expect(box.maxLength).toBe(250);
    expect(screen.getByText(/līdz 250 rakstzīmēm/)).toBeTruthy();
  });

  it("LRN-14 falls back to 6000 characters when core names no limit", () => {
    render(<Harness q={question({ answer_max_chars: undefined })} />);
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).maxLength).toBe(6000);
  });

  it("LRN-14 counts the characters as the learner writes", async () => {
    const user = userEvent.setup();
    render(<Harness q={question()} />);
    expect(screen.getByText("0 no 6000 rakstzīmēm")).toBeTruthy();
    await user.type(screen.getByRole("textbox"), "Aplej ar ūdeni");
    expect(screen.getByText("14 no 6000 rakstzīmēm")).toBeTruthy();
  });

  it("LRN-14 counts in English too", async () => {
    await i18n.changeLanguage("en");
    render(<Harness q={question()} />);
    expect(screen.getByText("0 of 6000 characters")).toBeTruthy();
    expect(screen.getByText(/up to 6000 characters/)).toBeTruthy();
  });

  it("LRN-14 grows to the height of the text", async () => {
    vi.spyOn(HTMLTextAreaElement.prototype, "scrollHeight", "get").mockReturnValue(420);
    const user = userEvent.setup();
    render(<Harness q={question()} />);
    const box = screen.getByRole("textbox") as HTMLTextAreaElement;
    await user.type(box, "Garš teksts");
    expect(box.style.height).toBe("420px");
  });

  it("shows no count under a choice question", () => {
    render(
      <Harness
        q={question({ type: "single", options: [{ id: "a", text: "Jā" }, { id: "b", text: "Nē" }], answer_max_chars: null })}
      />,
    );
    expect(screen.queryByText(/rakstzīmēm/)).toBeNull();
  });
});
