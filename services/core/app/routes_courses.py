"""Courses, modules, questions, tests, attempts, grades, and progress.

Courses, modules, and progress are built (#99); questions, the module test, and its attempts
are built (#104), as are AI drafting (#102), AI grading (#105), human review of grades
(#106), and the final test with per-test settings (#109). Problem reports live in
`routes_reports` (#107). The role guards match contracts/core.openapi.yaml (PRN-07, PRN-09,
SEC-19). A final test is written by instructors and administrators; a module test's settings
by instructors only, which `tests_service.edit_test` checks.

Every route that changes a course checks its owner (#305) with `courses_service.require_owner`
after visibility and before the course's state: an instructor who does not own the course gets
403 `not_course_owner`; a content owner passes, and an administrator on a final test.

`settings.module_pass_mark_percent` is the default pass mark of a module test: a test with a
stored pass mark uses its own.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Response
from sqlalchemy import Connection, Engine

from app import (
    attempts_service,
    course_progress,
    courses_service,
    drafting_jobs,
    level_service,
    practice_hints,
    practice_service,
    proposals_service,
    questions_service,
    review_service,
    tests_service,
)
from app.ai_grading import FreeTextGrader, get_free_text_grader
from app.config import Settings, get_settings
from app.course_schemas import (
    CourseOwnerWrite,
    CoursePatch,
    CourseWrite,
    ModuleOrder,
    ModulePatch,
    ModuleWrite,
)
from app.deck_client import DeckSource, get_deck_source
from app.deps import get_conn, get_db
from app.gateway_client import Gateway, get_gateway
from app.identity import Principal, bearer_token, get_principal, require_roles
from app.knowledge_client import KnowledgeCatalog, get_knowledge_catalog
from app.question_schemas import (
    AttemptAnswer,
    AttemptSubmit,
    FinalTestWrite,
    HintRequest,
    HumanGradeWrite,
    PracticeStart,
    QuestionDraftRequest,
    QuestionPatch,
    QuestionWrite,
    ReviewRequestWrite,
    TestPatch,
)
from app.routes_dashboard import instructor_scope
from app.routes_levels import runs_of
from app.visibility import LearnerScope, acting_learner, acting_scope, instructed_group

router = APIRouter(prefix="/v1")

Anyone = Annotated[Principal, Depends(get_principal)]
Instructor = Annotated[Principal, Depends(require_roles("instructor"))]
ContentOwner = Annotated[Principal, Depends(require_roles("content_owner"))]
Learner = Annotated[Principal, Depends(require_roles("learner"))]
Author = Annotated[Principal, Depends(require_roles("instructor", "content_owner"))]
TestAuthor = Annotated[Principal, Depends(require_roles("instructor", "admin"))]
Conn = Annotated[Connection, Depends(get_conn)]
Config = Annotated[Settings, Depends(get_settings)]
Catalog = Annotated[KnowledgeCatalog, Depends(get_knowledge_catalog)]
Token = Annotated[str, Depends(bearer_token)]
Lang = Annotated[Literal["lv", "en"], Query()]
Acting = Annotated[LearnerScope, Depends(acting_learner)]
Grader = Annotated[FreeTextGrader, Depends(get_free_text_grader)]
ADMIN = frozenset({"admin"})  # administrators write final tests on any course (#109)


@router.get("/catalog/courses")
def get_catalog_courses(principal: Anyone, conn: Conn):
    return courses_service.list_catalog(conn, principal)


@router.post("/courses", status_code=201)
def post_courses(body: CourseWrite, principal: Instructor, conn: Conn):
    course = courses_service.create_course(conn, principal, body.model_dump(mode="json"))
    return courses_service.course_json(conn, course)


@router.get("/courses/{course_id}")
def get_courses(course_id: str, principal: Anyone, conn: Conn):
    course = courses_service.require_course(conn, principal, course_id)
    return courses_service.course_json(conn, course)


@router.patch("/courses/{course_id}")
def patch_courses(course_id: str, body: CoursePatch, principal: Instructor, conn: Conn):
    course = courses_service.require_course(conn, principal, course_id)
    courses_service.require_owner(principal, course)
    fields = {k: v for k, v in body.model_dump(mode="json").items() if k in body.model_fields_set}
    for required in ("title", "safety_critical", "group_ids"):
        if fields.get(required, "") is None:
            raise HTTPException(status_code=422, detail=f"{required} cannot be null")
    edited = courses_service.edit_course(conn, principal, course, fields)
    return courses_service.course_json(conn, edited)


@router.delete("/courses/{course_id}", status_code=204)
def delete_courses(course_id: str, principal: Instructor, conn: Conn):
    course = courses_service.require_course(conn, principal, course_id)
    courses_service.require_owner(principal, course)
    courses_service.delete_course(conn, course)


@router.put("/courses/{course_id}/owner")
def put_courses_owner(course_id: str, body: CourseOwnerWrite, principal: Author, conn: Conn):
    course = courses_service.require_course(conn, principal, course_id)
    courses_service.require_owner(principal, course)
    moved = courses_service.transfer(conn, principal, course, body.owner_id)
    return courses_service.course_json(conn, moved)


@router.post("/courses/{course_id}/unpublish")
def post_courses_unpublish(course_id: str, principal: ContentOwner, conn: Conn):
    course = proposals_service.unpublish(conn, principal, course_id)
    return courses_service.course_json(conn, course)


@router.post("/courses/{course_id}/modules", status_code=201)
def post_courses_modules(
    course_id: str,
    body: ModuleWrite,
    principal: Instructor,
    conn: Conn,
    catalog: Catalog,
    token: Token,
):
    course = courses_service.require_course(conn, principal, course_id)
    courses_service.require_owner(principal, course)
    if course.status == "published":
        raise courses_service.course_published()
    linked = courses_service.resolve_document(catalog, token, body.document_id, body.version_id)
    module = courses_service.add_module(conn, course, body.model_dump(mode="json"), linked)
    return courses_service.module_json(module)


@router.put("/courses/{course_id}/modules/order")
def put_courses_modules_order(course_id: str, body: ModuleOrder, principal: Instructor, conn: Conn):
    course = courses_service.require_course(conn, principal, course_id)
    courses_service.require_owner(principal, course)
    modules = courses_service.set_order(conn, course, body.module_ids)
    return [courses_service.module_json(m) for m in modules]


@router.get("/modules/{module_id}")
def get_modules(module_id: str, principal: Anyone, conn: Conn):
    module, _ = courses_service.require_module(conn, principal, module_id)
    return courses_service.module_json(module)


@router.patch("/modules/{module_id}")
def patch_modules(
    module_id: str,
    body: ModulePatch,
    principal: Instructor,
    conn: Conn,
    catalog: Catalog,
    token: Token,
):
    module, course = courses_service.require_module(conn, principal, module_id)
    courses_service.require_owner(principal, course)
    if course.status == "published":
        raise courses_service.course_published()
    fields = {k: v for k, v in body.model_dump(mode="json").items() if k in body.model_fields_set}
    if fields.get("title", "") is None:
        raise HTTPException(status_code=422, detail="title cannot be null")
    linked = None
    if body.document_id is not None or body.version_id is not None:
        linked = courses_service.resolve_document(
            catalog, token, body.document_id or module.document_id, body.version_id
        )
    edited = courses_service.edit_module(conn, course, module, fields, linked)
    return courses_service.module_json(edited)


@router.delete("/modules/{module_id}", status_code=204)
def delete_modules(module_id: str, principal: Instructor, conn: Conn):
    module, course = courses_service.require_module(conn, principal, module_id)
    courses_service.require_owner(principal, course)
    courses_service.remove_module(conn, course, module)


@router.put("/modules/{module_id}/viewed-slides/{page}")
def put_modules_viewed_slides_page(
    module_id: str,
    page: Annotated[int, Path(ge=1)],
    scope: Annotated[LearnerScope, Depends(acting_learner)],
    principal: Anyone,
    conn: Conn,
    settings: Config,
):
    module, _ = courses_service.require_module(conn, principal, module_id)
    if not courses_service.page_in_module(module, page):
        raise HTTPException(status_code=422, detail="the module has no such slide")
    return course_progress.record_slide_view(
        conn, scope.learner_id, module, page, settings.module_pass_mark_percent
    )


@router.get("/modules/{module_id}/questions")
def get_modules_questions(
    module_id: str,
    principal: Author,
    conn: Conn,
    status: Literal["draft", "approved"] | None = None,
):
    module, _ = courses_service.require_module(conn, principal, module_id)
    return questions_service.list_questions(conn, module, status)


@router.post("/modules/{module_id}/questions", status_code=201)
def post_modules_questions(module_id: str, body: QuestionWrite, principal: Author, conn: Conn):
    module, course = courses_service.require_module(conn, principal, module_id)
    courses_service.require_owner(principal, course)
    return questions_service.create_question(conn, principal, module, body.model_dump(mode="json"))


@router.post("/modules/{module_id}/question-drafts", status_code=202)
def post_modules_question_drafts(
    module_id: str,
    principal: Author,
    token: Token,
    engine: Annotated[Engine, Depends(get_db)],
    settings: Config,
    deck_source: Annotated[DeckSource, Depends(get_deck_source)],
    gateway: Annotated[Gateway, Depends(get_gateway)],
    background: BackgroundTasks,
    body: QuestionDraftRequest | None = None,
):
    # No `Conn` here: the job calls a model and holds no transaction while it works (#176).
    job = drafting_jobs.start(engine, principal, module_id, settings, body)
    background.add_task(
        drafting_jobs.run,
        job["id"],
        engine,
        principal,
        token,
        settings,
        deck_source,
        gateway,
        body,
    )
    return job


@router.get("/modules/{module_id}/drafting-job")
def get_modules_drafting_job(module_id: str, principal: Author, conn: Conn):
    return drafting_jobs.latest_job(conn, principal, module_id)


@router.get("/drafting-jobs/{job_id}")
def get_drafting_jobs(job_id: str, principal: Author, conn: Conn):
    return drafting_jobs.read_job(conn, principal, job_id)


@router.get("/questions/{question_id}")
def get_questions(question_id: str, principal: Author, conn: Conn):
    question, _ = questions_service.require_question(conn, principal, question_id)
    return questions_service.question_json(conn, question)


@router.patch("/questions/{question_id}")
def patch_questions(question_id: str, body: QuestionPatch, principal: Author, conn: Conn):
    question, module = questions_service.require_question(conn, principal, question_id, lock=True)
    courses_service.require_owner_of(conn, principal, module.course_id)
    changes = {k: v for k, v in body.model_dump(mode="json").items() if k in body.model_fields_set}
    if any(v is None for k, v in changes.items() if k != "level"):  # null clears the level
        raise HTTPException(status_code=422, detail="a question field cannot be null")
    return questions_service.edit_question(conn, principal, question, module, changes)


@router.delete("/questions/{question_id}", status_code=204)
def delete_questions(question_id: str, principal: Author, conn: Conn):
    question, module = questions_service.require_question(conn, principal, question_id, lock=True)
    courses_service.require_owner_of(conn, principal, module.course_id)
    questions_service.discard_question(conn, principal, question)


@router.post("/questions/{question_id}/withdraw")
def post_questions_withdraw(question_id: str, principal: ContentOwner, conn: Conn):
    question, _ = questions_service.require_question(conn, principal, question_id, lock=True)
    return questions_service.withdraw_question(conn, principal, question)


@router.get("/questions/{question_id}/examples")
def get_questions_examples(
    question_id: str,
    _: ContentOwner,
    conn: Conn,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    lang: Lang = "lv",
):
    return review_service.list_examples(conn, question_id, limit, lang)


@router.delete("/questions/{question_id}/examples/{example_id}", status_code=204)
def delete_questions_examples(
    question_id: str, example_id: str, principal: ContentOwner, conn: Conn
):
    review_service.delete_example(conn, principal, question_id, example_id)


@router.get("/modules/{module_id}/test")
def get_modules_test(module_id: str, principal: Anyone, conn: Conn, settings: Config):
    module, _ = courses_service.require_module(conn, principal, module_id)
    test = tests_service.module_test(module)
    return tests_service.test_json(conn, test, settings.module_pass_mark_percent)


@router.post("/courses/{course_id}/final-test", status_code=201)
def post_courses_final_test(
    course_id: str, body: FinalTestWrite, principal: TestAuthor, conn: Conn, settings: Config
):
    course = courses_service.require_course(conn, principal, course_id)
    courses_service.require_owner(principal, course, ADMIN)
    test = tests_service.create_final_test(conn, principal, course, body.model_dump())
    return tests_service.test_json(conn, test, settings.module_pass_mark_percent)


@router.get("/tests/{test_id}")
def get_tests(test_id: str, principal: Anyone, conn: Conn, settings: Config):
    test = tests_service.require_test(conn, principal, test_id)
    return tests_service.test_json(conn, test, settings.module_pass_mark_percent)


@router.patch("/tests/{test_id}")
def patch_tests(test_id: str, body: TestPatch, principal: TestAuthor, conn: Conn, settings: Config):
    test = tests_service.require_test(conn, principal, test_id)
    courses_service.require_owner_of(conn, principal, test.course_id, ADMIN)
    fields = {k: v for k, v in body.model_dump().items() if k in body.model_fields_set}
    edited = tests_service.edit_test(conn, principal, test, fields)
    return tests_service.test_json(conn, edited, settings.module_pass_mark_percent)


@router.delete("/tests/{test_id}", status_code=204)
def delete_tests(test_id: str, principal: TestAuthor, conn: Conn):
    test = tests_service.require_test(conn, principal, test_id)
    courses_service.require_owner_of(conn, principal, test.course_id, ADMIN)
    tests_service.delete_test(conn, principal, test)


@router.post("/tests/{test_id}/attempts", status_code=201)
def post_tests_attempts(
    test_id: str,
    response: Response,
    scope: Acting,
    principal: Anyone,
    conn: Conn,
    settings: Config,
    lang: Lang = "lv",
):
    test = tests_service.require_test(conn, principal, test_id)
    default_mark = settings.module_pass_mark_percent
    attempt, created = attempts_service.start_attempt(conn, scope.learner_id, test, default_mark)
    if not created:
        response.status_code = 200
    return attempts_service.attempt_json(
        conn, attempt, lang, default_mark, settings.answer_max_chars
    )


@router.get("/test-attempts/{attempt_id}")
def get_test_attempts(
    attempt_id: str, scope: Acting, conn: Conn, settings: Config, lang: Lang = "lv"
):
    attempt = attempts_service.own_attempt(conn, scope.learner_id, attempt_id)
    return attempts_service.attempt_json(
        conn, attempt, lang, settings.module_pass_mark_percent, settings.answer_max_chars
    )


@router.post("/test-attempts/{attempt_id}/submit")
def post_test_attempts_submit(
    attempt_id: str,
    body: AttemptSubmit,
    principal: Anyone,
    engine: Annotated[Engine, Depends(get_db)],
    settings: Config,
    grader: Grader,
    lang: Lang = "lv",
):
    if any(len(a.text or "") > settings.answer_max_chars for a in body.answers):
        raise questions_service.unprocessable(
            f"a written answer holds at most {settings.answer_max_chars} characters"
        )
    # No request transaction here: the model may grade for minutes (#178).
    with engine.begin() as conn:
        learner_id = acting_scope(conn, principal).learner_id
    answers = [a.model_dump(mode="json") for a in body.answers]
    attempts_service.submit_attempt(engine, learner_id, attempt_id, answers, grader)
    with engine.begin() as conn:
        attempt = attempts_service.own_attempt(conn, learner_id, attempt_id)
        return attempts_service.result_json(conn, attempt, lang, settings.module_pass_mark_percent)


def _practice_count(body: PracticeStart | None, settings: Settings) -> int:
    return (body.count if body else None) or settings.practice_question_count


@router.post("/modules/{module_id}/practice-attempts", status_code=201)
def post_modules_practice_attempts(
    module_id: str,
    response: Response,
    scope: Acting,
    principal: Anyone,
    conn: Conn,
    settings: Config,
    body: PracticeStart | None = None,
    lang: Lang = "lv",
):
    module, course = courses_service.require_module(conn, principal, module_id)
    attempt, created = practice_service.start_practice(
        conn,
        scope.learner_id,
        course.id,
        module,
        _practice_count(body, settings),
        settings.weak_topic_misses,
        level_service.current(conn, scope.learner_id, course.id, runs_of(settings)),
    )
    if not created:
        response.status_code = 200
    return attempts_service.attempt_json(
        conn, attempt, lang, settings.module_pass_mark_percent, settings.answer_max_chars
    )


@router.post("/courses/{course_id}/practice-attempts", status_code=201)
def post_courses_practice_attempts(
    course_id: str,
    response: Response,
    scope: Acting,
    principal: Anyone,
    conn: Conn,
    settings: Config,
    body: PracticeStart | None = None,
    lang: Lang = "lv",
):
    course = courses_service.require_course(conn, principal, course_id)
    attempt, created = practice_service.start_practice(
        conn,
        scope.learner_id,
        course.id,
        None,
        _practice_count(body, settings),
        settings.weak_topic_misses,
        level_service.current(conn, scope.learner_id, course.id, runs_of(settings)),
    )
    if not created:
        response.status_code = 200
    return attempts_service.attempt_json(
        conn, attempt, lang, settings.module_pass_mark_percent, settings.answer_max_chars
    )


@router.post("/test-attempts/{attempt_id}/answers", status_code=201)
def post_test_attempts_answers(
    attempt_id: str,
    body: AttemptAnswer,
    principal: Anyone,
    engine: Annotated[Engine, Depends(get_db)],
    settings: Config,
    grader: Grader,
    lang: Lang = "lv",
):
    if len(body.text or "") > settings.answer_max_chars:
        raise questions_service.unprocessable(
            f"a written answer holds at most {settings.answer_max_chars} characters"
        )
    # No request transaction here: the model may grade a free-text answer for minutes (#178).
    with engine.begin() as conn:
        learner_id = acting_scope(conn, principal).learner_id
    answer = body.model_dump(mode="json")
    attempts_service.answer_practice(engine, learner_id, attempt_id, answer, grader)
    with engine.begin() as conn:
        attempt = attempts_service.own_attempt(conn, learner_id, attempt_id)
        feedback = attempts_service.practice_feedback_json(conn, attempt, body.question_id, lang)
        # The rule reads the answer just given, so the level here is the level after it (#226).
        level = level_service.current(
            conn, learner_id, attempt.practice_course_id, runs_of(settings)
        )
        return feedback | {"level": level}


@router.post("/test-attempts/{attempt_id}/questions/{question_id}/hints")
def post_test_attempts_questions_hints(
    attempt_id: str,
    question_id: str,
    body: HintRequest,
    principal: Anyone,
    engine: Annotated[Engine, Depends(get_db)],
    settings: Config,
    gateway: Annotated[Gateway, Depends(get_gateway)],
    lang: Lang = "lv",
):
    # No `Conn` here: step 1 may ask a model, and no transaction is held while it writes.
    with engine.begin() as conn:
        learner_id = acting_scope(conn, principal).learner_id
    return practice_hints.give_hint(
        engine, learner_id, attempt_id, question_id, body.step, lang, gateway, settings
    )


@router.post("/answers/{answer_id}/review-requests", status_code=201)
def post_answers_review_requests(
    answer_id: str,
    scope: Acting,
    conn: Conn,
    body: ReviewRequestWrite | None = None,
    lang: Lang = "lv",
):
    note = body.note if body else None
    return review_service.request_review(conn, scope.learner_id, answer_id, note, lang)


@router.get("/review-queue")
def get_review_queue(
    principal: Instructor,
    conn: Conn,
    state: Annotated[Literal["open", "resolved"], Query()] = "open",
    group_id: Annotated[str | None, Query()] = None,
    module_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    if group_id is not None:
        instructed_group(group_id, principal, conn)  # 404 for a group the caller does not instruct
    return review_service.review_queue(conn, principal, state, group_id, module_id, limit)


@router.post("/answers/{answer_id}/grades", status_code=201)
def post_answers_grades(
    answer_id: str, body: HumanGradeWrite, principal: Instructor, conn: Conn, lang: Lang = "lv"
):
    return review_service.grade_as_human(
        conn, principal, answer_id, body.verdict, body.points, body.comment, lang, body.reuse
    )


@router.get("/courses/{course_id}/progress")
def get_courses_progress(
    course_id: str,
    scope: Annotated[LearnerScope, Depends(acting_learner)],
    principal: Anyone,
    conn: Conn,
    settings: Config,
):
    course = courses_service.require_course(conn, principal, course_id)
    return course_progress.course_progress(
        conn, scope.learner_id, course.id, settings.module_pass_mark_percent
    )


@router.get("/learners/{learner_id}/courses/{course_id}/progress")
def get_learners_courses_progress(
    course_id: str,
    scope: Annotated[LearnerScope, Depends(instructor_scope)],
    principal: Anyone,
    conn: Conn,
    settings: Config,
):
    course = courses_service.require_course(conn, principal, course_id)
    taught = set(courses_service.group_ids_of(conn, course.id))
    if scope.group_ids is not None and not taught & scope.group_ids:
        raise courses_service.not_found()
    return course_progress.course_progress(
        conn, scope.learner_id, course.id, settings.module_pass_mark_percent
    )
