"""Courses, modules, questions, tests, attempts, grades, problem reports, and progress.

Contract first (ADR-0015, issue 98): every route here is authorized and answers 501 until its
implementation ticket lands (#99, #102, #104, #105, #106, #107, #109). The role guards already
match contracts/core.openapi.yaml, so a refused role gets 403 now and the same 403 later
(PRN-07, PRN-09, SEC-19). A final test is written by instructors and administrators; the
module-test case of PATCH and DELETE narrows to instructors when the route is built.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.identity import Principal, get_principal, require_roles
from app.routes_dashboard import instructor_scope
from app.visibility import LearnerScope

router = APIRouter(prefix="/v1")

Anyone = Annotated[Principal, Depends(get_principal)]
Instructor = Annotated[Principal, Depends(require_roles("instructor"))]
ContentOwner = Annotated[Principal, Depends(require_roles("content_owner"))]
Learner = Annotated[Principal, Depends(require_roles("learner"))]
Author = Annotated[Principal, Depends(require_roles("instructor", "content_owner"))]
TestAuthor = Annotated[Principal, Depends(require_roles("instructor", "admin"))]
Reporter = Annotated[Principal, Depends(require_roles("learner", "instructor"))]


def not_implemented() -> HTTPException:
    return HTTPException(status_code=501, detail="not implemented yet")


@router.get("/catalog/courses")
def get_catalog_courses(_: Anyone):
    raise not_implemented()


@router.post("/courses", status_code=201)
def post_courses(_: Instructor):
    raise not_implemented()


@router.get("/courses/{course_id}")
def get_courses(course_id: str, _: Anyone):
    raise not_implemented()


@router.patch("/courses/{course_id}")
def patch_courses(course_id: str, _: Instructor):
    raise not_implemented()


@router.delete("/courses/{course_id}", status_code=204)
def delete_courses(course_id: str, _: Instructor):
    raise not_implemented()


@router.post("/courses/{course_id}/unpublish", status_code=201)
def post_courses_unpublish(course_id: str, _: ContentOwner):
    raise not_implemented()


@router.post("/courses/{course_id}/modules", status_code=201)
def post_courses_modules(course_id: str, _: Instructor):
    raise not_implemented()


@router.put("/courses/{course_id}/modules/order")
def put_courses_modules_order(course_id: str, _: Instructor):
    raise not_implemented()


@router.get("/modules/{module_id}")
def get_modules(module_id: str, _: Anyone):
    raise not_implemented()


@router.patch("/modules/{module_id}")
def patch_modules(module_id: str, _: Instructor):
    raise not_implemented()


@router.delete("/modules/{module_id}", status_code=204)
def delete_modules(module_id: str, _: Instructor):
    raise not_implemented()


@router.put("/modules/{module_id}/viewed-slides/{page}")
def put_modules_viewed_slides_page(module_id: str, page: int, _: Learner):
    raise not_implemented()


@router.get("/modules/{module_id}/questions")
def get_modules_questions(module_id: str, _: Author):
    raise not_implemented()


@router.post("/modules/{module_id}/questions", status_code=201)
def post_modules_questions(module_id: str, _: Author):
    raise not_implemented()


@router.post("/modules/{module_id}/question-drafts", status_code=201)
def post_modules_question_drafts(module_id: str, _: Author):
    raise not_implemented()


@router.get("/questions/{question_id}")
def get_questions(question_id: str, _: Author):
    raise not_implemented()


@router.patch("/questions/{question_id}")
def patch_questions(question_id: str, _: Author):
    raise not_implemented()


@router.delete("/questions/{question_id}", status_code=204)
def delete_questions(question_id: str, _: Author):
    raise not_implemented()


@router.post("/questions/{question_id}/withdraw", status_code=201)
def post_questions_withdraw(question_id: str, _: ContentOwner):
    raise not_implemented()


@router.get("/modules/{module_id}/test")
def get_modules_test(module_id: str, _: Anyone):
    raise not_implemented()


@router.post("/courses/{course_id}/final-test", status_code=201)
def post_courses_final_test(course_id: str, _: TestAuthor):
    raise not_implemented()


@router.get("/tests/{test_id}")
def get_tests(test_id: str, _: Anyone):
    raise not_implemented()


@router.patch("/tests/{test_id}")
def patch_tests(test_id: str, _: TestAuthor):
    raise not_implemented()


@router.delete("/tests/{test_id}", status_code=204)
def delete_tests(test_id: str, _: TestAuthor):
    raise not_implemented()


@router.post("/tests/{test_id}/attempts", status_code=201)
def post_tests_attempts(test_id: str, _: Learner):
    raise not_implemented()


@router.get("/test-attempts/{attempt_id}")
def get_test_attempts(attempt_id: str, _: Learner):
    raise not_implemented()


@router.post("/test-attempts/{attempt_id}/submit", status_code=201)
def post_test_attempts_submit(attempt_id: str, _: Learner):
    raise not_implemented()


@router.post("/answers/{answer_id}/review-requests", status_code=201)
def post_answers_review_requests(answer_id: str, _: Learner):
    raise not_implemented()


@router.get("/review-queue")
def get_review_queue(_: Instructor):
    raise not_implemented()


@router.post("/answers/{answer_id}/grades", status_code=201)
def post_answers_grades(answer_id: str, _: Instructor):
    raise not_implemented()


@router.post("/problem-reports", status_code=201)
def post_problem_reports(_: Reporter):
    raise not_implemented()


@router.get("/problem-reports")
def get_problem_reports(_: ContentOwner):
    raise not_implemented()


@router.post("/problem-reports/{report_id}/close", status_code=201)
def post_problem_reports_close(report_id: str, _: ContentOwner):
    raise not_implemented()


@router.get("/courses/{course_id}/progress")
def get_courses_progress(course_id: str, _: Learner):
    raise not_implemented()


@router.get("/learners/{learner_id}/courses/{course_id}/progress")
def get_learners_courses_progress(
    course_id: str, _: Annotated[LearnerScope, Depends(instructor_scope)]
):
    raise not_implemented()
