"""INT-02, SEC-19: an instructor picks our content from inside the platform (#259, spec #216).

The platform is the emulator in `tests/lti_platform.py`: it sends the deep-linking request,
reads our signed response with the key set core serves, and launches the link it stored.
"""

import uuid

import pytest
from sqlalchemy import text

from tests import courses_helpers, lti_helpers
from tests.dashboard_helpers import build_course
from tests.lti_helpers import audit_count, deep_link_claims, launched, tail
from tests.lti_platform import (
    CONTENT_DEVELOPER,
    INSTRUCTOR,
    LAUNCH_URL,
    LEARNER,
    LTI,
    launch,
)

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses
configure = lti_helpers.configure
platform = lti_helpers.platform
leave_no_launched_rows = lti_helpers.leave_no_launched_rows

RESPOND = "/v1/lti/deep-link-response"
UNKNOWN = "6b1f0d9e-0000-4000-8000-000000000000"


@pytest.fixture
def course(login_as, catalog):
    """A published course of two modules, and nothing that assigns it to a platform's group."""
    return build_course(login_as("instructor1"), login_as("owner1"), [[["a"]], [["b"]]])


@pytest.fixture
def draft(login_as, catalog):
    return build_course(login_as("instructor1"), login_as("owner1"), [[["a"]]], published=False)


def picker(db_app, client, platform, sub="teacher-1", **settings):
    """An instructor's deep-linking launch: the session's client and the request's ID."""
    claims = deep_link_claims(platform, **settings)
    session, context = launched(db_app, client, platform, sub=sub, **claims)
    return session, context["deep_link"]["deep_link_id"]


def respond(session, deep_link_id, *items):
    return session.post(RESPOND, json={"deep_link_id": deep_link_id, "items": list(items)})


def item(target: str, title: str | None = None, **ids) -> dict:
    body = {"target": {"target": target, **ids}}
    if title is not None:
        body["title"] = title
    return body


# --- the signed response ---------------------------------------------------------------------


def test_int02_the_response_is_a_jwt_signed_with_our_key_that_the_platform_can_read(
    configure, platform, db_app, course
):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    module = course.modules[0]
    answer = respond(
        session,
        deep_link_id,
        item("module_test", "Pirmais tests", module_id=module["id"]),
        item("assistant", "Palīgs", course_id=course.id),
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["return_url"] == f"{platform.issuer}/deep-link-return"

    header, claims = platform.read_deep_link_response(client, answer.json()["jwt"])
    our_keys = client.get("/v1/lti/jwks").json()["keys"]
    assert header["alg"] == "RS256"
    assert header["kid"] == our_keys[0]["kid"]
    assert claims["iss"] == platform.client_id
    assert claims["aud"] == platform.issuer
    assert claims["exp"] - claims["iat"] == 300
    assert len(claims["nonce"]) >= 16
    assert claims[LTI + "message_type"] == "LtiDeepLinkingResponse"
    assert claims[LTI + "version"] == "1.3.0"
    assert claims[LTI + "deployment_id"] == platform.deployment_id
    assert claims[platform.DL + "data"] == "opaque-1"
    assert claims[platform.DL + "content_items"] == [
        {
            "type": "ltiResourceLink",
            "url": LAUNCH_URL,
            "title": "Pirmais tests",
            "custom": {"target": "module_test", "module_id": module["id"]},
            "lineItem": {"scoreMaximum": 100, "label": "Pirmais tests"},
        },
        {
            "type": "ltiResourceLink",
            "url": LAUNCH_URL,
            "title": "Palīgs",
            "custom": {"target": "assistant", "course_id": course.id},
        },
    ]


def test_int02_a_request_without_data_gets_a_response_without_data(
    configure, platform, db_app, course
):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform, data=None)
    answer = respond(session, deep_link_id, item("search"))
    _, claims = platform.read_deep_link_response(client, answer.json()["jwt"])
    assert platform.DL + "data" not in claims


def test_int02_an_item_without_a_title_takes_the_title_of_its_content(
    configure, platform, db_app, course
):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    module = course.modules[1]
    answer = respond(
        session,
        deep_link_id,
        item("course", course_id=course.id),
        item("module", module_id=module["id"]),
        item("module_test", module_id=module["id"]),
        item("final_test", course_id=course.id),
        item("practice", module_id=module["id"]),
        item("dashboard"),
    )
    assert answer.status_code == 200, answer.text
    _, claims = platform.read_deep_link_response(client, answer.json()["jwt"])
    items = claims[platform.DL + "content_items"]
    assert [entry["title"] for entry in items] == [
        "Pirmā palīdzība",
        "Modulis 2",
        "Modulis 2: tests",
        "Pirmā palīdzība: noslēguma tests",
        "Modulis 2: treniņš",
        "Grupas panelis",
    ]
    # Only the two graded tests ask the platform for a gradebook column; practice never does.
    assert ["lineItem" in entry for entry in items] == [False, False, True, True, False, False]


def test_int02_a_content_owner_may_answer_a_deep_linking_request(
    configure, platform, db_app, course
):
    registration = platform.registration(
        roles={LEARNER: "learner", CONTENT_DEVELOPER: "content_owner"}
    )
    client, _ = configure(platform, registrations=[registration])
    claims = {**deep_link_claims(platform), LTI + "roles": [CONTENT_DEVELOPER]}
    session, context = launched(db_app, client, platform, **claims)
    answer = respond(
        session, context["deep_link"]["deep_link_id"], item("course", course_id=course.id)
    )
    assert answer.status_code == 200, answer.text


def test_int02_a_response_writes_the_audit_event_with_the_targets_only(
    configure, platform, db_app, course, core_engine
):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    respond(session, deep_link_id, item("course", "Mans nosaukums", course_id=course.id))
    instructor = lti_helpers.user_of(core_engine, platform, "teacher-1")
    (entry,) = tail(core_engine)
    assert entry["action"] == "lti.deep_link"
    assert entry["actor"] == instructor.id
    assert entry["target"] == platform.registration_id
    assert entry["detail"] == {
        "deployment": platform.deployment_id,
        "items": [{"launch_target": "course", "course_id": course.id, "module_id": None}],
    }


# --- refusals --------------------------------------------------------------------------------


def test_int02_a_request_is_answered_once(configure, platform, db_app, course, core_engine):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    assert respond(session, deep_link_id, item("search")).status_code == 200
    before = audit_count(core_engine)
    again = respond(session, deep_link_id, item("search"))
    assert again.status_code == 409
    assert again.json()["code"] == "lti_deep_link_used"
    assert audit_count(core_engine) == before


def test_int02_a_refused_response_leaves_the_request_open(configure, platform, db_app, course):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    assert respond(session, deep_link_id, item("course", course_id=UNKNOWN)).status_code == 422
    assert respond(session, deep_link_id, item("course", course_id=course.id)).status_code == 200


def test_sec19_a_request_of_another_user_an_unknown_one_and_an_old_one_look_alike(
    configure, platform, db_app, course, core_engine
):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    other, other_id = picker(db_app, client, platform, sub="teacher-2")
    answers = [
        respond(other, deep_link_id, item("search")),
        respond(session, UNKNOWN, item("search")),
    ]
    with core_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE core.lti_deep_link_requests "
                "SET created_at = now() - interval '61 minutes' WHERE id = :id"
            ),
            {"id": other_id},
        )
    answers.append(respond(other, other_id, item("search")))
    for answer in answers:
        assert answer.status_code == 404, answer.text
        assert answer.json()["code"] == "lti_deep_link_unknown"
    # The first request is still its owner's to answer.
    assert respond(session, deep_link_id, item("search")).status_code == 200


def test_int02_a_learner_cannot_answer_a_deep_linking_request(configure, platform, db_app, course):
    client, _ = configure(platform)
    claims = {**deep_link_claims(platform), LTI + "roles": [LEARNER]}
    session, context = launched(db_app, client, platform, **claims)
    answer = respond(session, context["deep_link"]["deep_link_id"], item("search"))
    assert answer.status_code == 403


def test_int02_the_route_needs_a_session_and_a_registration(configure, platform, db_app):
    client, _ = configure(platform)
    body = {"deep_link_id": UNKNOWN, "items": [item("search")]}
    assert client.post(RESPOND, json=body).status_code == 401
    session, _ = picker(db_app, client, platform)
    configure()  # no registration: the tool is off
    answer = session.post(RESPOND, json=body)
    assert answer.status_code == 404
    assert answer.json()["code"] == "lti_disabled"


def test_int02_a_platform_that_takes_one_item_gets_one(configure, platform, db_app, course):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform, accept_multiple=False)
    assert respond(session, deep_link_id, item("search"), item("assistant")).status_code == 422
    assert respond(session, deep_link_id, item("search")).status_code == 200


@pytest.mark.parametrize(
    "bad",
    [
        {"target": {"target": "course"}},  # the needed ID is missing
        {"target": {"target": "module", "module_id": "not-a-uuid"}},
        {"target": {"target": "certificate"}},
        {"target": {"target": "practice"}},
        {"target": {"target": "search"}, "title": ""},
        {"target": {"target": "search"}, "title": "x" * 201},
        {"target": {"target": "search"}, "url": "https://elsewhere.test"},
        {"target": {"target": "search", "user_id": "zs-k4m7q2x9"}},
        {"target": {"target": "course", "course_id": UNKNOWN}},
        {"target": {"target": "module_test", "module_id": UNKNOWN}},
    ],
)
def test_int02_an_invalid_item_is_unprocessable(configure, platform, db_app, course, bad):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    assert respond(session, deep_link_id, bad).status_code == 422
    assert respond(session, deep_link_id).status_code == 422  # no item at all
    assert respond(session, deep_link_id, *[item("search")] * 21).status_code == 422


def test_int02_a_draft_course_is_no_page_for_a_learner_but_its_administration_links(
    configure, platform, db_app, draft
):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    module_id = draft.modules[0]["id"]
    for learner_page in (
        item("course", course_id=draft.id),
        item("module", module_id=module_id),
        item("module_test", module_id=module_id),
        item("final_test", course_id=draft.id),
    ):
        assert respond(session, deep_link_id, learner_page).status_code == 422
    assert (
        respond(session, deep_link_id, item("course_admin", course_id=draft.id)).status_code == 200
    )


# --- the stored link launches ----------------------------------------------------------------


def stored_link(client, platform, session, deep_link_id, *items) -> list[dict]:
    """What the platform keeps of our response: the custom parameters of each link."""
    answer = respond(session, deep_link_id, *items)
    assert answer.status_code == 200, answer.text
    _, claims = platform.read_deep_link_response(client, answer.json()["jwt"])
    return [entry["custom"] for entry in claims[platform.DL + "content_items"]]


def test_int02_a_learner_who_launches_the_stored_link_lands_on_its_target(
    configure, platform, db_app, course, core_engine
):
    client, _ = configure(platform)
    session, deep_link_id = picker(db_app, client, platform)
    module_id = course.modules[0]["id"]
    (custom,) = stored_link(
        client, platform, session, deep_link_id, item("module", module_id=module_id)
    )
    # The course's owner opens the new link once, which assigns the course to the context's group.
    lti_helpers.own_course(db_app, client, platform, core_engine, course.id, "teacher-1")
    launch(
        client, platform, sub="teacher-1", **{LTI + "roles": [INSTRUCTOR], LTI + "custom": custom}
    )
    learner, context = launched(db_app, client, platform, sub="pupil-1", **{LTI + "custom": custom})
    assert context["target"] == {"target": "module", "module_id": module_id}
    opened = learner.get(f"/v1/modules/{module_id}")
    assert opened.status_code == 200, opened.text


# --- a launch assigns the course to the context's group --------------------------------------


def catalog_ids(session) -> list[str]:
    return [entry["id"] for entry in session.get("/v1/catalog/courses").json()]


@pytest.mark.parametrize("through", ["course", "module"])
def test_sec19_an_instructors_launch_of_a_course_assigns_it_to_the_contexts_group(
    configure, platform, db_app, course, core_engine, through
):
    client, _ = configure(platform)
    custom = (
        {"target": "course", "course_id": course.id}
        if through == "course"
        else {"target": "module_test", "module_id": course.modules[1]["id"]}
    )
    pupil, context = launched(db_app, client, platform, sub="pupil-1", **{LTI + "custom": custom})
    assert catalog_ids(pupil) == []  # nothing assigned the course yet

    lti_helpers.own_course(db_app, client, platform, core_engine, course.id, "teacher-1")
    launch(
        client, platform, sub="teacher-1", **{LTI + "roles": [INSTRUCTOR], LTI + "custom": custom}
    )
    assigned, launch_entry = tail(core_engine, 2)
    instructor = lti_helpers.user_of(core_engine, platform, "teacher-1")
    assert assigned["action"] == "course.assign_group"
    assert assigned["actor"] == instructor.id
    assert assigned["target"] == course.id
    assert assigned["detail"] == {"group_id": context["group_id"], "via": "lti"}
    assert launch_entry["action"] == "lti.launch"
    assert catalog_ids(pupil) == [course.id]
    assert pupil.get(f"/v1/courses/{course.id}").status_code == 200

    # A second launch finds the assignment and writes no second event.
    before = audit_count(core_engine)
    launch(
        client, platform, sub="teacher-1", **{LTI + "roles": [INSTRUCTOR], LTI + "custom": custom}
    )
    assert audit_count(core_engine) == before + 1


@pytest.mark.parametrize("through", ["course", "module"])
def test_sec19_an_instructor_who_does_not_own_the_course_assigns_nothing(
    configure, platform, db_app, course, core_engine, through
):
    """#305: assigning a course to a group changes the course, so only its owner does it."""
    client, _ = configure(platform)
    custom = (
        {"target": "course", "course_id": course.id}
        if through == "course"
        else {"target": "module_test", "module_id": course.modules[1]["id"]}
    )
    pupil, _ = launched(db_app, client, platform, sub="pupil-1", **{LTI + "custom": custom})
    before = audit_count(core_engine)
    response = launch(
        client, platform, sub="teacher-1", **{LTI + "roles": [INSTRUCTOR], LTI + "custom": custom}
    )
    assert response.status_code == 303, response.text
    (entry,) = tail(core_engine, 1)
    assert entry["action"] == "lti.launch"
    assert audit_count(core_engine) == before + 1  # the launch alone, no assignment
    assert catalog_ids(pupil) == []
    with core_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.learning_course_groups")).scalar() == 1


def test_sec19_a_learners_launch_never_assigns_a_course(
    configure, platform, db_app, course, core_engine
):
    client, _ = configure(platform)
    custom = {"target": "course", "course_id": course.id}
    before = audit_count(core_engine)
    pupil, _ = launched(db_app, client, platform, sub="pupil-1", **{LTI + "custom": custom})
    assert audit_count(core_engine) == before + 1  # the launch itself
    assert catalog_ids(pupil) == []
    assert pupil.get(f"/v1/courses/{course.id}").status_code == 404


def test_sec19_a_launch_of_a_tool_or_an_unknown_course_assigns_nothing(
    configure, platform, db_app, course, core_engine
):
    client, _ = configure(platform)
    before = audit_count(core_engine)
    for custom in ({"target": "dashboard"}, {"target": "course", "course_id": str(uuid.uuid4())}):
        response = launch(
            client,
            platform,
            sub="teacher-1",
            **{LTI + "roles": [INSTRUCTOR], LTI + "custom": custom},
        )
        assert response.status_code == 303, response.text
    assert audit_count(core_engine) == before + 2
    with core_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.learning_course_groups")).scalar() == 1
