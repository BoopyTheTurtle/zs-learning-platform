"""Request bodies of the module summary operations (contracts/core.openapi.yaml, #243).

No write schema has a field for `status`, `version`, `origin`, or the approver: a summary starts
as a draft and only an approved proposal changes that (CNT-03, PRN-07).
"""

from pydantic import Field, model_validator

from app.course_schemas import Strict
from app.question_schemas import BilingualText


class SummarySentenceWrite(Strict):
    text: BilingualText | None
    quote: str = Field(min_length=1, max_length=600)
    page: int = Field(ge=1, strict=True)


class KeyTermWrite(Strict):
    term: BilingualText
    definition: BilingualText | None
    quote: str = Field(min_length=1, max_length=600)
    page: int = Field(ge=1, strict=True)


class ModuleSummaryWrite(Strict):
    sentences: list[SummarySentenceWrite] | None = Field(default=None, min_length=1, max_length=8)
    terms: list[KeyTermWrite] | None = Field(default=None, max_length=12)

    @model_validator(mode="after")
    def _one_list_at_least(self) -> "ModuleSummaryWrite":
        if self.sentences is None and self.terms is None:
            raise ValueError("give sentences, terms, or both")
        return self
