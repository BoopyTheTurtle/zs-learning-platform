"""Problem-report routes (LRN-15, SEC-19). Logic lives in `app.reports_service`."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Connection

from app import reports_service
from app.deps import get_conn
from app.identity import Principal, require_roles

router = APIRouter(prefix="/v1", tags=["reports"])

Reporter = Annotated[Principal, Depends(require_roles("learner", "instructor"))]
ContentOwner = Annotated[Principal, Depends(require_roles("content_owner"))]
Conn = Annotated[Connection, Depends(get_conn)]


def get_question_locator() -> reports_service.QuestionLocator:
    """Tests override this until questions are in the database."""
    return reports_service.locate_question


class ProblemTarget(BaseModel):
    type: Literal["question", "module_page"]
    question_id: UUID | None = None
    module_id: UUID | None = None
    page: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def names_what_its_type_needs(self):
        if self.type == "question" and self.question_id is None:
            raise ValueError("a question target needs question_id")
        if self.type == "module_page" and (self.module_id is None or self.page is None):
            raise ValueError("a module_page target needs module_id and page")
        return self


class ProblemReportWrite(BaseModel):
    target: ProblemTarget
    note: str = Field(min_length=1, max_length=1000)


class ProblemReportClose(BaseModel):
    owner_note: str = Field(min_length=1, max_length=1000)


@router.post("/problem-reports", status_code=201)
def post_problem_reports(
    body: ProblemReportWrite,
    principal: Reporter,
    conn: Conn,
    locator: Annotated[reports_service.QuestionLocator, Depends(get_question_locator)],
):
    target = body.target.model_dump(mode="json")
    return reports_service.file_report(conn, principal, target, body.note, locator)


@router.get("/problem-reports")
def get_problem_reports(
    principal: Annotated[Principal, Depends(require_roles("content_owner", "instructor"))],
    conn: Conn,
    status: Literal["open", "closed"] = "open",
    course_id: UUID | None = None,
    module_id: UUID | None = None,
):
    # An instructor reads the reports of the courses they created, and no others (LRN-15).
    only_creator = None if "content_owner" in principal.roles else principal.sub
    return reports_service.queue(conn, status, course_id, module_id, only_creator)


@router.post("/problem-reports/{report_id}/close")
def post_problem_reports_close(
    report_id: UUID, body: ProblemReportClose, principal: ContentOwner, conn: Conn
):
    return reports_service.close_report(conn, principal, report_id, body.owner_note)
