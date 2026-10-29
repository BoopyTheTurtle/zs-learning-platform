"""Shared helpers for the question and module-test tests."""

from tests.courses_helpers import PAGES, add_module, make_course, publish


def question_body(module, **overrides):
    """A valid single-choice question: option `a` is right. Its source is slide 2."""
    body = {
        "type": "single",
        "text": {"lv": "Kas jādara vispirms?", "en": "What comes first?"},
        "explanation": {"lv": "Vispirms drošība.", "en": "Safety comes first."},
        "options": [
            {"id": "a", "text": {"lv": "Pārbaudīt drošību", "en": "Check safety"}, "correct": True},
            {"id": "b", "text": {"lv": "Skriet", "en": "Run"}, "correct": False},
            {"id": "c", "text": {"lv": "Gaidīt", "en": "Wait"}, "correct": False},
        ],
        "source": {
            "document_id": module["document_id"],
            "version_id": module["version_id"],
            "page": 2,
        },
        "topics": ["safety"],
        **overrides,
    }
    return body


def multi_body(module, **overrides):
    """A multi-select question: `a` and `b` are right, `c` is wrong."""
    options = [
        {"id": "a", "text": {"lv": "Viens"}, "correct": True},
        {"id": "b", "text": {"lv": "Divi"}, "correct": True},
        {"id": "c", "text": {"lv": "Trīs"}, "correct": False},
    ]
    return question_body(module, type="multi", options=options, **overrides)


def free_text_body(module, **overrides):
    body = question_body(module, type="free_text", **overrides)
    del body["options"]
    body["expected_points"] = [{"lv": "Drošība", "en": "Safety"}]
    return body


def write_question(client, module, body):
    response = client.post(f"/v1/modules/{module['id']}/questions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def approve(owner, question):
    approved = owner.post(f"/v1/proposals/{question['proposal_id']}/approve")
    assert approved.status_code == 200, approved.text
    return owner.get(f"/v1/questions/{question['id']}").json()


def approved_question(instructor, owner, module, body=None):
    return approve(owner, write_question(instructor, module, body or question_body(module)))


__all__ = [
    "PAGES",
    "add_module",
    "approve",
    "approved_question",
    "free_text_body",
    "make_course",
    "multi_body",
    "publish",
    "question_body",
    "write_question",
]
