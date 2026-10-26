"""Seeded users for the dev identity provider. Replaced by OIDC later (SEC-02)."""

DEV_USERS: dict[str, dict] = {
    "learner1": {"roles": ["learner"], "clearance": "internal"},
    "instructor1": {"roles": ["instructor"], "clearance": "internal"},
    "owner1": {"roles": ["content_owner"], "clearance": "restricted"},
    "admin1": {"roles": ["admin"], "clearance": "restricted"},
}
