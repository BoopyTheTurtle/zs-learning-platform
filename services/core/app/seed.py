"""Idempotent demo seed: obviously fake users and groups for the dev identity provider.

Run: `python -m app.seed`. The core image runs it after the migrations only when
CORE_SEED_DEMO=1. Production sets CORE_SEED_DEMO=0.

Rules for the data below (SEC-18, ADR-0008, ADR-0012):
- No real names, units, or places. Users are pseudonymous IDs; `learner1` and the like are
  login handles for the demo only.
- Every demo user shares the password from DEV_USER_PASSWORD.
- Every seeded user is a demo account (`users.demo`): fake, so its free-text answers may reach
  the labeled hosted model when the showcase is on (ADR-0014). Real users never come from here.
- Running the seed twice changes nothing. It never deletes: a person who removes a demo user
  from this file removes it from the database by hand.
"""

from dataclasses import dataclass

from sqlalchemy import Connection, select, update
from sqlalchemy.dialects.postgresql import insert

from app import passwords
from app.config import get_settings
from app.db import get_engine
from app.models import groups, memberships, users


@dataclass(frozen=True)
class DemoUser:
    id: str
    username: str
    roles: tuple[str, ...]
    clearance: str


ALPHA = "grp-4k9x2m"
BRAVO = "grp-8q3w7z"

DEMO_GROUPS = {ALPHA: "Demo group Alpha", BRAVO: "Demo group Bravo"}

DEMO_USERS = (
    DemoUser("zs-k4m7q2x9", "learner1", ("learner",), "internal"),
    DemoUser("zs-t8w3b6n5", "learner2", ("learner",), "internal"),
    DemoUser("zs-h2r9d7c4", "learner3", ("learner",), "internal"),
    DemoUser("zs-p6v5j8f3", "learner4", ("learner",), "internal"),
    DemoUser("zs-g3y8s2a7", "instructor1", ("instructor",), "internal"),
    DemoUser("zs-e9u4z6m2", "instructor2", ("instructor",), "internal"),
    DemoUser("zs-c7n2x5k8", "owner1", ("content_owner",), "restricted"),
    DemoUser("zs-r5q8w3t6", "admin1", ("admin",), "restricted"),
    # The second approval of an AI-drafted question in a safety-critical course (#244).
    DemoUser("zs-m6d2k9w4", "medic1", ("medical_reviewer",), "internal"),
)

# (group, user id, member role). learner4 sits in both groups; each instructor sees one.
DEMO_MEMBERSHIPS = (
    (ALPHA, "zs-k4m7q2x9", "learner"),
    (ALPHA, "zs-t8w3b6n5", "learner"),
    (ALPHA, "zs-p6v5j8f3", "learner"),
    (BRAVO, "zs-h2r9d7c4", "learner"),
    (BRAVO, "zs-p6v5j8f3", "learner"),
    (ALPHA, "zs-g3y8s2a7", "instructor"),
    (BRAVO, "zs-e9u4z6m2", "instructor"),
)


def seed(conn: Connection, password: str) -> None:
    for group_id, label in DEMO_GROUPS.items():
        conn.execute(
            insert(groups)
            .values(id=group_id, label=label)
            .on_conflict_do_update(index_elements=["id"], set_={"label": label})
        )
    for user in DEMO_USERS:
        _upsert_user(conn, user, password)
    for group_id, user_id, member_role in DEMO_MEMBERSHIPS:
        conn.execute(
            insert(memberships)
            .values(group_id=group_id, user_id=user_id, member_role=member_role)
            .on_conflict_do_nothing()
        )


def _upsert_user(conn: Connection, user: DemoUser, password: str) -> None:
    existing = conn.execute(select(users.c.password_hash).where(users.c.id == user.id)).first()
    if existing is None:
        conn.execute(
            insert(users).values(
                id=user.id,
                username=user.username,
                password_hash=passwords.hash_password(password),
                roles=sorted(user.roles),
                clearance=user.clearance,
                demo=True,
            )
        )
        return
    values = {
        "username": user.username,
        "roles": sorted(user.roles),
        "clearance": user.clearance,
        "demo": True,
    }
    # Hash again only when the password changed, so a second run writes the same rows.
    if not passwords.verify_password(existing.password_hash, password):
        values["password_hash"] = passwords.hash_password(password)
    conn.execute(update(users).where(users.c.id == user.id).values(**values))


def main() -> None:
    settings = get_settings()
    with get_engine().begin() as conn:
        seed(conn, settings.dev_user_password)
    print(f"seeded {len(DEMO_USERS)} demo users in {len(DEMO_GROUPS)} groups")


if __name__ == "__main__":
    main()
