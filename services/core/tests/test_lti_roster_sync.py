"""INT-04, SEC-19, SEC-03, SEC-18: course members in the platform are the group in ours (#261).

The platform is the emulator in `tests/lti_platform.py`: its `Services` object answers the
roster service (Names and Role Provisioning Services 2.0) through core's outbound seam. A test
drives the worker's step by hand: `sync` runs one pass at a chosen time.
"""

import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import lti_roster, lti_services, lti_worker
from app.config import get_settings
from app.main import app
from tests import courses_helpers, lti_helpers
from tests.dashboard_helpers import build_course
from tests.lti_helpers import as_session, audit_count, launched, tail, user_of
from tests.lti_platform import (
    ADMINISTRATOR,
    CONTENT_DEVELOPER,
    INSTRUCTOR,
    LEARNER,
    LTI,
    MEMBERSHIP,
    NRPS_CLAIM,
    SCOPE_NRPS,
    Services,
)

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses
configure = lti_helpers.configure
platform = lti_helpers.platform
leave_no_launched_rows = lti_helpers.leave_no_launched_rows

NOTHING = {"synced": 0, "failed": 0, "added": 0, "removed": 0, "changed": 0}
HOUR = dt.timedelta(hours=1)
EVERYONE = {
    "teacher-1": "instructor",
    "pupil-1": "learner",
    "pupil-2": "learner",
    "pupil-3": "learner",
}


@pytest.fixture(autouse=True)
def no_cached_tokens():
    lti_services.forget_tokens()
    yield
    lti_services.forget_tokens()


class World:
    """One platform course with a roster of three learners and an instructor."""

    def __init__(self, db_app, client, platform, engine) -> None:
        self.db_app, self.client, self.platform, self.engine = db_app, client, platform, engine
        self.services = Services(platform, client)
        for sub in ("pupil-1", "pupil-2", "pupil-3"):
            self.services.enrol(sub, LEARNER)
        self.services.enrol("teacher-1", INSTRUCTOR)

    def launch(self, sub, *roles, nrps=True, **claims):
        """A launch of the course; `nrps` False leaves the roster claim out."""
        claims[LTI + "roles"] = list(roles or [LEARNER])
        if nrps is True:
            claims[NRPS_CLAIM] = self.services.nrps_claim()
        elif nrps:
            claims[NRPS_CLAIM] = nrps
        return launched(self.db_app, self.client, self.platform, sub=sub, **claims)

    def teacher(self, **claims):
        """The instructor's launch: the session's client and the group of the course."""
        session, context = self.launch("teacher-1", INSTRUCTOR, **claims)
        return session, context["group_id"]

    def sync(self, after: dt.timedelta = dt.timedelta(0), every: bool = False) -> dict:
        settings = app.dependency_overrides[get_settings]()
        now = dt.datetime.now(dt.UTC) + after
        return lti_roster.sync_due(self.engine, settings, self.services, now=now, every=every)

    def members(self, group_id) -> dict[str, str]:
        """The group as the database holds it: platform subject -> role in the group."""
        with self.engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT i.subject, m.member_role FROM core.memberships m "
                    "JOIN core.lti_identities i ON i.user_id = m.user_id WHERE m.group_id = :g"
                ),
                {"g": group_id},
            )
            return {row.subject: row.member_role for row in rows}

    def user(self, sub):
        return user_of(self.engine, self.platform, sub)

    def refreshed(self, session: TestClient) -> TestClient:
        """The session after the web app swapped its stale token for a fresh one (#251)."""
        renewed = TestClient(self.db_app).post(
            "/v1/auth/refresh", headers={"Authorization": session.headers["Authorization"]}
        )
        assert renewed.status_code == 200, renewed.text
        return as_session(self.db_app, renewed.json())


@pytest.fixture
def world(configure, platform, db_app, core_engine):
    client, _ = configure(platform)
    return World(db_app, client, platform, core_engine)


def stale(response) -> bool:
    return response.status_code == 401 and response.json().get("code") == "token_stale"


# --- the roster becomes the group ------------------------------------------------------------


def test_int04_an_instructors_launch_brings_the_whole_roster_into_the_group(world):
    teacher, group_id = world.teacher()
    assert world.members(group_id) == {"teacher-1": "instructor"}  # the launch alone
    assert world.sync() == {"synced": 1, "failed": 0, "added": 3, "removed": 0, "changed": 0}
    assert world.members(group_id) == EVERYONE
    learners = teacher.get(f"/v1/groups/{group_id}/learners")  # the teacher's token still holds
    assert learners.status_code == 200, learners.text
    assert len(learners.json()) == 3
    assert world.sync() == NOTHING  # nothing is due until the interval has passed


def test_int04_the_roster_is_read_with_a_token_for_the_roster_scope_only(world):
    world.teacher()
    world.sync()
    (request,) = world.services.token_requests
    assert request.form["scope"] == SCOPE_NRPS
    (read,) = world.services.of("GET", "/memberships")
    assert read.url == world.services.memberships_url()
    assert read.headers["Authorization"].startswith("Bearer ")
    assert read.headers["Accept"] == "application/vnd.ims.lti-nrps.v2.membershipcontainer+json"


def test_sec18_a_member_who_never_launched_gets_a_pseudonymous_user(world):
    world.teacher()
    world.sync()
    user = world.user("pupil-2")
    assert user.id.startswith("zs-") and user.username == f"lti-{user.id}"
    assert user.password_hash == "!"  # nobody signs in with it
    assert (user.roles, user.clearance, user.active, user.demo) == (
        ["learner"],
        "public",
        True,
        False,
    )
    assert user.access_changed_at is None  # a new user has no token to make stale


def test_int04_a_synced_member_who_then_launches_is_the_same_user(world):
    world.teacher()
    world.sync()
    before = world.user("pupil-2")
    world.launch("pupil-2")
    assert world.user("pupil-2").id == before.id
    with world.engine.connect() as conn:
        count = conn.execute(
            text(
                "SELECT count(*) FROM core.lti_identities WHERE subject = 'pupil-2' AND issuer = :i"
            ),
            {"i": world.platform.issuer},
        ).scalar()
    assert count == 1


def test_int04_a_roster_of_several_pages_is_read_whole(world):
    world.services.page_size = 2
    _, group_id = world.teacher()
    assert world.sync()["added"] == 3
    assert world.members(group_id) == EVERYONE
    assert len(world.services.of("GET", "/memberships")) == 2


def test_int04_only_active_members_with_a_course_role_join(world):
    world.services.enrol("pupil-4", LEARNER, status="Inactive")
    world.services.enrol("pupil-5", LEARNER, status="Deleted")
    world.services.enrol("guest-1", MEMBERSHIP + "Mentor")
    world.services.enrol("short-1", "Learner")  # a short context role is still a learner
    world.services.members["context-1"] += ["not a member", {"roles": [LEARNER]}, {"user_id": 7}]
    _, group_id = world.teacher()
    world.sync()
    assert world.members(group_id) == {**EVERYONE, "short-1": "learner"}
    assert world.user("pupil-4") is None and world.user("guest-1") is None


# --- a removed member and the scope of an instructor (SEC-19) ------------------------------


@pytest.fixture
def course(login_as, catalog):
    return build_course(login_as("instructor1"), login_as("owner1"), [[["a"]]])


def test_sec19_a_removed_learner_loses_the_group_and_the_course(world, course):
    lti_helpers.own_course(
        world.db_app, world.client, world.platform, world.engine, course.id, "teacher-1"
    )
    link = {LTI + "custom": {"target": "course", "course_id": course.id}}
    teacher, group_id = world.teacher(**link)  # the owner's launch assigns the course (#305)
    pupil, _ = world.launch("pupil-1", **link)
    world.sync()
    assert pupil.get(f"/v1/courses/{course.id}").status_code == 200
    pupil_id = world.user("pupil-1").id
    assert teacher.get(f"/v1/learners/{pupil_id}").status_code == 200

    world.services.drop("pupil-1")
    assert world.sync(after=HOUR) == {
        "synced": 1,
        "failed": 0,
        "added": 0,
        "removed": 1,
        "changed": 0,
    }
    assert "pupil-1" not in world.members(group_id)
    # The learner's token named the group: it is refused, and the fresh one has no group.
    assert stale(pupil.get(f"/v1/courses/{course.id}"))
    pupil = world.refreshed(pupil)
    assert pupil.get(f"/v1/courses/{course.id}").status_code == 404
    assert pupil.get("/v1/catalog/courses").json() == []
    # The instructor's own membership did not change; their scope lost the learner at once.
    assert teacher.get(f"/v1/learners/{pupil_id}").status_code == 404
    listed = [learner["id"] for learner in teacher.get(f"/v1/groups/{group_id}/learners").json()]
    assert pupil_id not in listed and len(listed) == 2
    # The user stays, without the group: results are not deleted with a membership.
    assert world.user("pupil-1").id == pupil_id


def test_sec19_a_removed_instructor_loses_the_groups_scope(world):
    teacher, group_id = world.teacher()
    world.sync()
    for path in ("learners", "dashboard", "lti/grade-posts"):
        assert teacher.get(f"/v1/groups/{group_id}/{path}").status_code == 200, path
    pupil_id = world.user("pupil-1").id

    world.services.drop("teacher-1")
    assert world.sync(after=HOUR)["removed"] == 1
    assert stale(teacher.get(f"/v1/groups/{group_id}/learners"))
    teacher = world.refreshed(teacher)
    for path in ("learners", "dashboard", "lti/grade-posts"):
        assert teacher.get(f"/v1/groups/{group_id}/{path}").status_code == 404, path
    assert teacher.get(f"/v1/learners/{pupil_id}").status_code == 404
    assert teacher.get("/v1/review-queue", params={"group_id": group_id}).status_code == 404


def test_sec19_a_role_change_in_the_platform_follows_in_the_group(world):
    teacher, group_id = world.teacher()
    world.sync()
    world.services.enrol("teacher-1", LEARNER)  # the platform demotes the instructor
    world.services.enrol("pupil-3", INSTRUCTOR)  # and promotes a learner
    assert world.sync(after=HOUR) == {
        "synced": 1,
        "failed": 0,
        "added": 0,
        "removed": 0,
        "changed": 2,
    }
    assert world.members(group_id) == {**EVERYONE, "teacher-1": "learner", "pupil-3": "instructor"}
    teacher = world.refreshed(teacher)
    assert teacher.get(f"/v1/groups/{group_id}/learners").status_code == 404


def test_sec19_a_learner_added_by_the_sync_enters_the_instructors_scope(world):
    teacher, group_id = world.teacher()
    world.sync()
    world.services.enrol("pupil-9", LEARNER)
    world.sync(after=HOUR)
    newcomer = world.user("pupil-9").id
    assert teacher.get(f"/v1/learners/{newcomer}").status_code == 200
    listed = [learner["id"] for learner in teacher.get(f"/v1/groups/{group_id}/learners").json()]
    assert newcomer in listed


def test_sec19_a_learner_who_launched_before_the_sync_gets_a_stale_token_when_moved(world):
    world.teacher()
    pupil, _ = world.launch("pupil-1")
    assert pupil.get("/v1/me").status_code == 200
    world.sync()  # pupil-1 stays a learner: their token still names the right groups
    assert pupil.get("/v1/me").status_code == 200
    world.services.enrol("pupil-1", INSTRUCTOR)
    world.sync(after=HOUR)
    assert stale(pupil.get("/v1/me"))


def test_int04_a_member_who_launched_but_is_not_on_the_roster_leaves_at_the_sync(world):
    _, group_id = world.teacher()
    world.launch("visitor-1")  # the platform let them launch, and does not list them
    assert "visitor-1" in world.members(group_id)
    assert world.sync()["removed"] == 1
    assert world.members(group_id) == EVERYONE


# --- what a roster never does (SEC-03) -------------------------------------------------------


def test_sec03_a_roster_grants_the_two_course_roles_only_and_never_a_clearance(
    configure, platform, db_app, core_engine
):
    roles = {
        LEARNER: "learner",
        INSTRUCTOR: "instructor",
        CONTENT_DEVELOPER: "content_owner",
        ADMINISTRATOR: "admin",
    }
    client, _ = configure(platform, registrations=[platform.registration(roles=roles)])
    world = World(db_app, client, platform, core_engine)
    world.services.enrol("boss-1", ADMINISTRATOR)
    world.services.enrol("author-1", CONTENT_DEVELOPER)
    world.services.enrol("both-1", ADMINISTRATOR, CONTENT_DEVELOPER, LEARNER)
    world.services.members["context-1"].append(
        {"user_id": "cleared-1", "roles": [LEARNER], "clearance": "restricted"}
    )
    _, group_id = world.teacher()
    world.sync()
    assert world.user("boss-1") is None and world.user("author-1") is None
    assert world.user("both-1").roles == ["learner"]
    assert world.user("cleared-1").clearance == "public"
    assert world.members(group_id) == {**EVERYONE, "both-1": "learner", "cleared-1": "learner"}
    with core_engine.connect() as conn:
        granted = conn.execute(
            text(
                "SELECT count(*) FROM core.users u JOIN core.lti_identities i ON i.user_id = u.id "
                "WHERE i.issuer = :i AND (u.roles && ARRAY['admin', 'content_owner', "
                "'medical_reviewer'] OR u.clearance <> 'public')"
            ),
            {"i": platform.issuer},
        ).scalar()
    assert granted == 0


def test_sec03_a_sync_leaves_the_roles_and_the_clearance_of_a_known_user_alone(world):
    world.launch("pupil-1")
    known = world.user("pupil-1")
    with world.engine.begin() as conn:  # our administrator raised the clearance
        conn.execute(
            text("UPDATE core.users SET clearance = 'internal' WHERE id = :u"), {"u": known.id}
        )
    world.services.enrol("pupil-1", INSTRUCTOR)
    _, group_id = world.teacher()
    before = audit_count(world.engine)
    world.sync()
    after = world.user("pupil-1")
    assert (after.roles, after.clearance) == (["learner"], "internal")
    assert world.members(group_id)["pupil-1"] == "instructor"  # the group follows the platform
    entries = tail(world.engine, audit_count(world.engine) - before)
    assert [entry["action"] for entry in entries] == ["group.sync"]  # no `user.access`


def test_sec03_a_user_our_administrator_deactivated_stays_out(world):
    world.launch("pupil-1")
    with world.engine.begin() as conn:
        conn.execute(
            text("UPDATE core.users SET active = false WHERE id = :u"),
            {"u": world.user("pupil-1").id},
        )
    _, group_id = world.teacher()
    world.sync()
    assert "pupil-1" not in world.members(group_id)
    assert world.user("pupil-1").active is False


# --- names never arrive (SEC-18, ADR-0012) ---------------------------------------------------


def test_sec18_no_name_and_no_email_of_the_roster_reaches_any_table(world, core_engine):
    """The platform sends a name, its parts, an e-mail address, and a picture with every
    member. Every table of core is read whole afterwards: none holds any of them."""
    teacher, group_id = world.teacher()
    world.sync()
    sent = json.dumps(world.services.members["context-1"], ensure_ascii=False)
    assert "Bērziņš" in sent and "@platform.test" in sent  # the platform did send them
    with core_engine.connect() as conn:
        tables = conn.execute(
            text(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'core' AND c.relkind = 'r' "
                "AND has_table_privilege(c.oid, 'SELECT') ORDER BY 1"
            )
        ).scalars()
        dump = {
            table: json.dumps(
                [
                    dict(row)
                    for row in conn.execute(text(f'SELECT * FROM core."{table}"')).mappings()
                ],
                default=str,
                ensure_ascii=False,
            )
            for table in tables
        }
    assert {"users", "lti_identities", "memberships", "audit_log", "lti_contexts"} <= set(dump)
    assert "pupil-2" in dump["lti_identities"]  # the subject is what core keeps
    for table, content in dump.items():
        for private in ("Bērziņš", "Jānis", "@platform.test", "avatar", "lis-person"):
            assert private not in content, f"{private} in {table}"
    for route in (f"/v1/groups/{group_id}/learners", f"/v1/groups/{group_id}/dashboard"):
        body = teacher.get(route).text
        assert "Bērziņš" not in body and "@platform.test" not in body


def test_int04_each_sync_writes_one_audit_event_with_ids_and_counts(world):
    _, group_id = world.teacher()
    world.launch("visitor-1")
    visitor = world.user("visitor-1").id
    before = audit_count(world.engine)
    world.sync()
    assert audit_count(world.engine) == before + 1
    (entry,) = tail(world.engine)
    assert (entry["action"], entry["actor"], entry["target"]) == (
        "group.sync",
        "service:core",
        group_id,
    )
    added = sorted(world.user(sub).id for sub in ("pupil-1", "pupil-2", "pupil-3"))
    assert entry["detail"] == {
        "registration": world.platform.registration_id,
        "members": 4,
        "created": 3,
        "added": 3,
        "removed": 1,
        "changed": 0,
        "added_ids": added,
        "removed_ids": [visitor],
        "changed_ids": [],
    }


# --- when a sync runs ------------------------------------------------------------------------


def test_int04_a_learners_launch_asks_for_no_sync(configure, platform, db_app, core_engine):
    client, _ = configure(platform, lti_roster_interval_s=0)  # no schedule: launches only
    world = World(db_app, client, platform, core_engine)
    world.launch("pupil-1")
    assert world.sync() == NOTHING
    assert world.services.calls == []
    world.teacher()
    assert world.sync()["synced"] == 1
    assert world.sync(after=24 * HOUR) == NOTHING


def test_int04_the_roster_is_read_again_on_the_schedule(world):
    _, group_id = world.teacher()
    world.sync()
    world.services.enrol("pupil-9", LEARNER)
    assert world.sync(after=dt.timedelta(minutes=14)) == NOTHING  # the interval is 15 minutes
    assert world.sync(after=dt.timedelta(minutes=16))["added"] == 1
    assert world.members(group_id)["pupil-9"] == "learner"


def test_int04_an_operator_can_sync_every_course_at_once(world):
    world.teacher()
    world.sync()
    world.services.enrol("pupil-9", LEARNER)
    assert world.sync(every=True)["added"] == 1


def test_int04_a_course_whose_launches_named_no_roster_service_is_never_synced(world):
    _, group_id = world.teacher(nrps=False)
    assert world.sync(every=True) == NOTHING
    assert world.services.calls == []
    assert world.members(group_id) == {"teacher-1": "instructor"}


def test_int04_one_pass_of_the_worker_sends_scores_and_syncs_rosters(world):
    world.teacher()
    settings = app.dependency_overrides[get_settings]()
    done = lti_worker.run_once(world.engine, settings, world.services)
    assert done == {
        "grades": {"sent": 0, "retry": 0, "failed": 0},
        "rosters": {"synced": 1, "failed": 0, "added": 3, "removed": 0, "changed": 0},
    }
    again = lti_worker.run_once(world.engine, settings, world.services, ("rosters",), True)
    assert again == {"rosters": {**NOTHING, "synced": 1}}  # every course, though none is due


# --- failures and forged addresses -----------------------------------------------------------


def test_int04_a_roster_that_cannot_be_read_changes_nothing(world):
    _, group_id = world.teacher()
    world.launch("visitor-1")
    world.services.down = True
    before = audit_count(world.engine)
    assert world.sync() == {**NOTHING, "failed": 1}
    assert "visitor-1" in world.members(group_id)  # nobody leaves on a failed read
    assert audit_count(world.engine) == before
    world.services.down = False
    assert world.sync(after=dt.timedelta(minutes=5)) == NOTHING  # the next try waits its interval
    assert world.sync(after=dt.timedelta(minutes=16))["synced"] == 1


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_int04_a_refused_roster_changes_nothing(world, status):
    _, group_id = world.teacher()
    world.services.roster_status = status
    assert world.sync() == {**NOTHING, "failed": 1}
    assert world.members(group_id) == {"teacher-1": "instructor"}


def test_int04_a_roster_whose_second_page_fails_changes_nothing(world):
    world.services.page_size = 2
    world.services.fail_page = 2
    _, group_id = world.teacher()
    assert world.sync() == {**NOTHING, "failed": 1}
    assert world.members(group_id) == {"teacher-1": "instructor"}
    assert world.user("pupil-2") is None  # no user is made from half a roster


def test_sec19_a_roster_service_on_another_host_is_refused_and_audited(world):
    forged = {"context_memberships_url": "https://collector.test/nrps/context-1/memberships"}
    world.launch("teacher-1", INSTRUCTOR, nrps=forged)
    refused, launch_entry = tail(world.engine, 2)
    assert refused["action"] == "lti.service_refused"
    assert refused["detail"] == {"service": "nrps", "code": "lti_service_host"}
    assert launch_entry["action"] == "lti.launch"
    assert world.sync(every=True) == NOTHING
    assert world.services.calls == []


def test_sec19_a_next_page_on_another_host_is_not_followed(world):
    world.services.page_size = 2
    world.services.next_link = "https://collector.test/nrps/context-1/memberships?page=2"
    _, group_id = world.teacher()
    assert world.sync() == {**NOTHING, "failed": 1}
    assert world.members(group_id) == {"teacher-1": "instructor"}
    assert all(call.url.startswith(world.platform.issuer) for call in world.services.calls)
