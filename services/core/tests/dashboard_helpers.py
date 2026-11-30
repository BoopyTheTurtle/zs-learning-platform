"""Shared helpers for the dashboard and recommendation tests on database courses (#171).

Everything is built through the HTTP routes: a published course, its modules, approved
single-choice questions with topics (option `a` is right in each), and submitted attempts.
"""

from types import SimpleNamespace

from app.seed import ALPHA
from tests.courses_helpers import ID, PAGES, add_module, make_course, publish
from tests.questions_helpers import approved_question, question_body

TOURNIQUET, SAFETY, AIRWAY = "Žņaugs", "Drošība", "Elpceļi"


def build_course(instructor, owner, topics, groups=(ALPHA,), published=True, **fields):
    """A course with one module per entry of `topics` and one approved question per topic list.

    `topics=[[[TOURNIQUET], [SAFETY]], [[AIRWAY]]]` gives two modules: the first holds two
    questions, the second one. Modules are titled "Modulis 1" / "Module 1" and so on.
    """
    made = make_course(instructor, groups=groups, **fields)
    modules, questions = [], []
    for number, per_question in enumerate(topics, start=1):
        module = add_module(
            instructor,
            made["id"],
            title={"lv": f"Modulis {number}", "en": f"Module {number}"},
        )
        modules.append(module)
        questions.append(
            [
                approved_question(instructor, owner, module, question_body(module, topics=tags))
                for tags in per_question
            ]
        )
    if published:
        publish(instructor, owner, made["id"], questions=False)
    return SimpleNamespace(id=made["id"], modules=modules, questions=questions)


def take(learner, test_id, wrong=(), skip=(), texts=None):
    """Start and submit an attempt at a test. Questions in `wrong` get option `b`, those in
    `skip` no answer, those in `texts` a free-text answer, and the rest the right option `a`.
    `wrong` and `skip` hold question JSON or IDs. Returns the result."""
    texts = texts or {}
    started = learner.post(f"/v1/tests/{test_id}/attempts")
    assert started.status_code == 201, started.text
    attempt = started.json()
    missed, skipped = _ids(wrong), _ids(skip)
    answers = []
    for question in attempt["questions"]:
        if question["id"] in skipped:
            continue
        if question["id"] in texts:
            answers.append({"question_id": question["id"], "text": texts[question["id"]]})
            continue
        chosen = ["b"] if question["id"] in missed else ["a"]
        answers.append({"question_id": question["id"], "option_ids": chosen})
    response = learner.post(f"/v1/test-attempts/{attempt['id']}/submit", json={"answers": answers})
    assert response.status_code == 200, response.text
    return response.json()


def _ids(questions):
    return {q["id"] if isinstance(q, dict) else q for q in questions}


def view_all(learner, module):
    for page in range(1, PAGES + 1):
        assert learner.put(f"/v1/modules/{module['id']}/viewed-slides/{page}").status_code == 200


def dashboard(client, group=ALPHA, **query):
    return client.get(f"/v1/groups/{group}/dashboard", params={"lang": "en", **query})


def learner_row(body, username):
    return next(x for x in body["learners"] if x["id"] == ID[username])


def module_ref(course, index, lang="en"):
    """The `ModuleRef` of the course's module at `index`, as the contract shapes it."""
    module = course.modules[index]
    return {"id": module["id"], "course_id": course.id, "title": module["title"][lang]}
