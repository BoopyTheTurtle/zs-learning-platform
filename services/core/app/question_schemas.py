"""Request bodies of the question, test, and test-attempt operations
(contracts/core.openapi.yaml).

No write schema has a field for `status`, `version`, `origin`, or the approver: a question
starts as a draft and only an approved proposal changes that (CNT-02, PRN-07).
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool, model_validator

from app.course_schemas import Strict

# 1 remember, 2 understand, 3 apply. Strict, so neither "3" nor true passes for a level.
Level = Annotated[int, Field(strict=True, ge=1, le=3)]


class BilingualText(Strict):
    lv: str = Field(min_length=1)
    en: str = ""


class ExpectedPointWrite(BilingualText):
    """One thing a correct written answer must contain. The weight says how much the point
    counts in the score: covered weight over total weight (#233)."""

    weight: int = Field(default=1, ge=1, le=10, strict=True)


class ChoiceOptionWrite(Strict):
    id: str | None = Field(default=None, min_length=1, max_length=40)
    text: BilingualText
    correct: bool


class SourceRef(Strict):
    document_id: UUID
    version_id: UUID
    page: int = Field(ge=1)


class QuestionWrite(Strict):
    type: Literal["single", "multi", "free_text"]
    critical: bool = False
    tier: Literal["CLS", "medic"] = "CLS"
    level: Level | None = None
    text: BilingualText
    explanation: BilingualText
    options: list[ChoiceOptionWrite] | None = None
    expected_points: list[ExpectedPointWrite] | None = None
    grader: Literal["ai", "human"] = "human"
    source: SourceRef
    topics: list[str] = Field(default_factory=list)


class QuestionPatch(Strict):
    type: Literal["single", "multi", "free_text"] | None = None
    critical: bool | None = None
    tier: Literal["CLS", "medic"] | None = None
    level: Level | None = None
    text: BilingualText | None = None
    explanation: BilingualText | None = None
    options: list[ChoiceOptionWrite] | None = None
    expected_points: list[ExpectedPointWrite] | None = None
    grader: Literal["ai", "human"] | None = None
    source: SourceRef | None = None
    topics: list[str] | None = None


class ModuleDraw(BaseModel):
    module_id: UUID
    count: int = Field(ge=1)


class FinalComposition(BaseModel):
    """`question_ids` belongs to mode `pick`, `per_module` to mode `random_per_module`; the
    service checks that the mode's own list is there and drops the other."""

    mode: Literal["pick", "random_per_module"]
    question_ids: list[UUID] | None = None
    per_module: list[ModuleDraw] | None = None


class FinalTestWrite(Strict):
    pass_mark_percent: int = Field(default=80, ge=1, le=100)
    max_attempts: int | None = Field(default=2, ge=1)  # null is unlimited
    composition: FinalComposition


class TestPatch(Strict):
    """Only the fields the caller sent change. `max_attempts: null` lifts the limit."""

    pass_mark_percent: int | None = Field(default=None, ge=1, le=100)
    max_attempts: int | None = Field(default=None, ge=1)
    composition: FinalComposition | None = None


class AttemptAnswer(Strict):
    question_id: UUID
    option_ids: list[str] | None = None
    # The length limit is configuration (`Settings.answer_max_chars`); the submit route holds it.
    text: str | None = None


class PracticeStart(Strict):
    """`count` unset draws the setting's default (`CORE_PRACTICE_QUESTION_COUNT`)."""

    count: int | None = Field(default=None, ge=1, le=20)


class HintRequest(Strict):
    """1 the nudge, 2 the slide, 3 the approved explanation."""

    step: int = Field(ge=1, le=3, strict=True)


class AttemptSubmit(Strict):
    answers: list[AttemptAnswer]


class ReviewRequestWrite(Strict):
    """The learner's request for a human review of an AI grade; the note is optional."""

    note: str | None = Field(default=None, min_length=1, max_length=500)


class HumanGradeWrite(Strict):
    """There is no field for `evaluated_by`: a grade made through the API is always human."""

    verdict: Literal["correct", "incorrect"] | None = None
    # A written answer only: one judgement per expected point, in order (#233).
    points: list[StrictBool] | None = Field(default=None, min_length=1)
    # False keeps this decision out of the question's confirmed examples (#235).
    reuse: StrictBool = True
    comment: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _verdict_or_points(self) -> "HumanGradeWrite":
        if self.verdict is None and self.points is None:
            raise ValueError("a grade holds `verdict`, `points`, or both")
        if self.verdict is not None and self.points is not None:
            if (self.verdict == "correct") != all(self.points):
                raise ValueError("`verdict` is `correct` exactly when every point is covered")
        return self


class PageRange(Strict):
    """Pages of a document version, both ends included, counted from 1."""

    first: int = Field(ge=1, strict=True)
    last: int = Field(ge=1, strict=True)

    @model_validator(mode="after")
    def _ordered(self):
        if self.last < self.first:
            raise ValueError("last must be at least first")
        return self


class DraftSeed(Strict):
    question_id: UUID
    direction: Literal["similar", "harder", "easier"]


class QuestionDraftRequest(Strict):
    """How to steer one drafting run (#240). Every field is optional."""

    count: int | None = Field(default=None, ge=1, le=20, strict=True)
    free_text_count: int | None = Field(default=None, ge=0, le=20, strict=True)
    levels: list[Level] | None = Field(default=None, min_length=1, max_length=3)
    pages: PageRange | None = None
    seed: DraftSeed | None = None

    @model_validator(mode="after")
    def _consistent(self):
        if self.levels is not None and len(set(self.levels)) != len(self.levels):
            raise ValueError("levels must not repeat")
        if self.seed is not None and (self.free_text_count is not None or self.levels is not None):
            raise ValueError(
                "a seed sets the type and the level: no free_text_count or levels with it"
            )
        if (
            self.count is not None
            and self.free_text_count is not None
            and self.free_text_count > self.count
        ):
            raise ValueError("free_text_count must not exceed count")
        return self
