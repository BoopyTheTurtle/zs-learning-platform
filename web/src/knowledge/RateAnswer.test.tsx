// ANA-03 (#247): a person rates an answer helpful or not, once. The service is faked.
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../auth/api";
import i18n from "../i18n";
import AnswerView from "./AnswerView";
import type { AnswerResult } from "./types";

const auth = vi.hoisted(() => ({ knowledge: vi.fn() }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => auth }));

const ID = "b2000000-0000-4000-8000-000000000002";
const refused: AnswerResult = {
  answer_id: ID,
  status: "refused",
  mode: "quotes",
  answer: null,
  explanation: [],
  citations: [],
  refusal: { reason: "no_source", message: "Nav avota.", pointer: null },
  ai: null,
};

afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await i18n.changeLanguage("lv");
});

function show(result: AnswerResult) {
  render(
    <MemoryRouter>
      <AnswerView result={result} />
    </MemoryRouter>,
  );
}

describe("rating an answer", () => {
  it("ANA-03 sends the rating to the answer's own route and thanks the asker", async () => {
    auth.knowledge.mockResolvedValue({ rating: "not_helpful" });
    show(refused);
    await userEvent.click(screen.getByRole("button", { name: "Nepalīdzēja" }));
    expect(auth.knowledge).toHaveBeenCalledWith(`/v1/answers/${ID}/rating`, {
      method: "POST",
      body: JSON.stringify({ rating: "not_helpful" }),
    });
    expect(await screen.findByText("Paldies, novērtējums saglabāts.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Palīdzēja" })).toBeNull();
  });

  it("ANA-03 shows 'already rated' on a 409", async () => {
    auth.knowledge.mockRejectedValue(new ApiError(409, "already_rated"));
    show(refused);
    await userEvent.click(screen.getByRole("button", { name: "Palīdzēja" }));
    expect(await screen.findByText("Šo atbildi jau esat novērtējis.")).toBeTruthy();
  });

  it("ANA-03 keeps the buttons and shows an error on another failure", async () => {
    auth.knowledge.mockRejectedValue(new ApiError(500, "boom"));
    show(refused);
    await userEvent.click(screen.getByRole("button", { name: "Palīdzēja" }));
    expect((await screen.findByRole("alert")).textContent).toContain("neizdevās");
    expect(screen.getByRole("button", { name: "Palīdzēja" })).toBeTruthy();
  });

  it("ANA-03 offers no rating when the service stored no outcome", () => {
    show({ ...refused, answer_id: null });
    expect(screen.queryByRole("button", { name: "Palīdzēja" })).toBeNull();
  });
});
