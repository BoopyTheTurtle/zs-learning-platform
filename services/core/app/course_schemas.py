"""Request bodies of the course and module operations (contracts/core.openapi.yaml)."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    """The contract sets `unevaluatedProperties: false`: an unknown field is a 422."""

    model_config = ConfigDict(extra="forbid")


class LocalizedText(Strict):
    lv: str = Field(min_length=1)
    en: str


class CourseWrite(Strict):
    title: LocalizedText
    description: LocalizedText | None = None
    safety_critical: bool
    group_ids: list[str]


class CoursePatch(Strict):
    title: LocalizedText | None = None
    description: LocalizedText | None = None
    safety_critical: bool | None = None
    group_ids: list[str] | None = None


class CourseOwnerWrite(Strict):
    owner_id: str = Field(min_length=1, max_length=200)


class ModuleWrite(Strict):
    title: LocalizedText
    outcomes: str | None = Field(default=None, max_length=600)
    document_id: UUID
    version_id: UUID | None = None
    position: int | None = Field(default=None, ge=1)
    first_page: int | None = Field(default=None, ge=1)
    last_page: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _range_whole(self):
        _check_range(self.first_page, self.last_page)
        return self


def _check_range(first: int | None, last: int | None) -> None:
    if (first is None) != (last is None):
        raise ValueError("first_page and last_page go together")
    if first is not None and last is not None and first > last:
        raise ValueError("first_page is after last_page")


class ModulePatch(Strict):
    title: LocalizedText | None = None
    outcomes: str | None = Field(default=None, max_length=600)
    document_id: UUID | None = None
    version_id: UUID | None = None
    position: int | None = Field(default=None, ge=1)
    first_page: int | None = Field(default=None, ge=1)
    last_page: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _range_whole(self):
        given = {"first_page", "last_page"} & self.model_fields_set
        if given and len(given) != 2:
            raise ValueError("send first_page and last_page together")
        _check_range(self.first_page, self.last_page)
        return self


class ModuleOrder(Strict):
    module_ids: list[UUID]
