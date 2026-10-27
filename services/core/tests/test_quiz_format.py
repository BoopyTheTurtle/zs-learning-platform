"""CNT-01, LRN-09: the two optional question fields the test loop adds (`area`, `blocks`)."""

import pytest
from pydantic import ValidationError

from app.content_format import Question

BASE = {
    "id": "q-9.1-01",
    "lesson": "9.1",
    "objective": "ELO-90",
    "critical": False,
    "tier": "CLS",
    "source": {"doc": "Fixture Document", "date": "2026-01-01", "section": "Fixture 1"},
    "text": {"lv": "TESTS", "en": "FIXTURE"},
    "explanation": {"lv": "TESTS", "en": "FIXTURE"},
    "topics": ["fixture-tag"],
}
APPROVAL = {
    "status": "approved",
    "approved_by": "fixture-owner",
    "approved_at": "2026-01-01T00:00:00Z",
}


def tap(options, status="draft", answer=None):
    extra = APPROVAL if status == "approved" else {"status": "draft"}
    return {
        **BASE,
        **extra,
        "type": "tap_on_picture",
        "image": "images/p.svg",
        "options": options,
        "answer": answer or {"zone": "a"},
    }


def zone(zone_id, **area):
    box = {"x": 10, "y": 10, "w": 20, "h": 20, **area}
    return {"id": zone_id, "text": {"lv": zone_id, "en": zone_id}, "area": box}


def test_an_approved_tap_question_with_areas_is_valid():
    Question.model_validate(tap([zone("a"), zone("b")], status="approved"))


def test_a_draft_tap_question_may_wait_for_its_areas():
    """The real draft q-1.4-03 has none yet; the content owner adds them before approval."""
    Question.model_validate(tap([], status="draft", answer={"zone": "above_wound_over_uniform"}))


def test_an_approved_tap_question_needs_areas():
    with pytest.raises(ValidationError, match="each with an area"):
        Question.model_validate(tap([], status="approved"))


def test_the_answer_zone_must_be_one_of_the_areas():
    with pytest.raises(ValidationError, match="answer zone"):
        Question.model_validate(tap([zone("a"), zone("b")], answer={"zone": "c"}))


@pytest.mark.parametrize(
    "box",
    [{"x": 90, "w": 20}, {"y": 95, "h": 10}, {"w": 0}, {"x": -1}, {"h": 101}],
)
def test_an_area_must_lie_inside_the_picture(box):
    with pytest.raises(ValidationError):
        Question.model_validate(tap([zone("a", **box), zone("b")]))


def test_only_tap_questions_take_an_area():
    data = {
        **BASE,
        **APPROVAL,
        "type": "single_choice",
        "options": [zone("a"), zone("b")],
        "answer": {"option": "a"},
    }
    with pytest.raises(ValidationError, match="only tap_on_picture"):
        Question.model_validate(data)


def test_blocks_name_lesson_blocks_without_repeats():
    ok = {**BASE, **APPROVAL, "type": "true_false", "answer": {"value": True}}
    assert Question.model_validate({**ok, "blocks": ["steps", "picture"]}).blocks == [
        "steps",
        "picture",
    ]
    assert Question.model_validate(ok).blocks == []
    for bad in (["nope"], ["steps", "steps"]):
        with pytest.raises(ValidationError):
            Question.model_validate({**ok, "blocks": bad})
