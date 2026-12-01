"""Table definitions for identity, audit, and settings. Migrations create them.
Queries import from here.

No column holds a name. Users are known by pseudonymous ID (SEC-18); the customer keeps the
mapping to real people outside this database (ADR-0012).
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    String,
    Table,
    Text,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from app.db import SCHEMA, metadata

ROLES = ("learner", "instructor", "content_owner", "admin", "medical_reviewer")
CLEARANCES = ("public", "internal", "restricted")

users = Table(
    "users",
    metadata,
    Column("id", Text, primary_key=True),  # pseudonymous ID; the JWT `sub`
    Column("username", Text, nullable=False, unique=True),  # login handle; opaque in the demo
    Column("password_hash", Text, nullable=False),
    Column("roles", ARRAY(Text), nullable=False),
    Column("clearance", Text, nullable=False),
    Column("active", Boolean, nullable=False, server_default=true()),
    # A fake learner of the showcase: its answers may reach the labeled hosted model (ADR-0014).
    Column("demo", Boolean, nullable=False, server_default=false()),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    # When clearance, roles, or group membership last changed; a token issued before is stale
    # (SEC-19, #251). Null: nothing changed since the user was created. Set by `access.stamp`.
    Column("access_changed_at", DateTime(timezone=True), nullable=True),
)

groups = Table(
    "groups",
    metadata,
    Column("id", Text, primary_key=True),  # opaque group ID
    Column("label", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

memberships = Table(
    "memberships",
    metadata,
    Column(
        "group_id", Text, ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("user_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), primary_key=True),
    Column("member_role", Text, primary_key=True),  # 'learner' or 'instructor'
)

audit_log = Table(
    "audit_log",
    metadata,
    Column("seq", BigInteger, primary_key=True, autoincrement=False),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("actor", Text, nullable=False),  # pseudonymous ID, or service:<name>
    Column("action", Text, nullable=False),
    Column("target", Text, nullable=False),
    Column("detail", JSONB, nullable=False),
    Column("prev_hash", String(64), nullable=False),
    Column("hash", String(64), nullable=False, unique=True),
)

app_settings = Table(
    "app_settings",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", JSONB, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
