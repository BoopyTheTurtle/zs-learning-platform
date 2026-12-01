"""Request bodies of the course and module operations (contracts/core.openapi.yaml)."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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


class ModulePatch(Strict):
    title: LocalizedText | None = None
    outcomes: str | None = Field(default=None, max_length=600)
    document_id: UUID | None = None
    version_id: UUID | None = None
    position: int | None = Field(default=None, ge=1)


class ModuleOrder(Strict):
    module_ids: list[UUID]
