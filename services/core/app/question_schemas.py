"""Request bodies of the question and test-attempt operations (contracts/core.openapi.yaml).

No write schema has a field for `status`, `version`, `origin`, or the approver: a question
starts as a draft and only an approved proposal changes that (CNT-02, PRN-07).
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.course_schemas import Strict

# 1 remember, 2 understand, 3 apply. Strict, so neither "3" nor true passes for a level.
Level = Annotated[int, Field(strict=True, ge=1, le=3)]


class BilingualText(Strict):
    lv: str = Field(min_length=1)
    en: str = ""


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
    expected_points: list[BilingualText] | None = None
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
    expected_points: list[BilingualText] | None = None
    grader: Literal["ai", "human"] | None = None
    source: SourceRef | None = None
    topics: list[str] | None = None


class AttemptAnswer(Strict):
    question_id: UUID
    option_ids: list[str] | None = None
    text: str | None = Field(default=None, max_length=2000)


class AttemptSubmit(Strict):
    answers: list[AttemptAnswer]


class HumanGradeWrite(Strict):
    """There is no field for `evaluated_by`: a grade made through the API is always human."""

    verdict: Literal["correct", "incorrect"]
    comment: str | None = Field(default=None, max_length=1000)
