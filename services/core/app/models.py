"""Table definitions for identity data. Migration 0002 creates them; queries import from here.

No column holds a name. Users are known by pseudonymous ID (SEC-18); the customer keeps the
mapping to real people outside this database (ADR-0012).
"""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Table,
    Text,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY

from app.db import SCHEMA, metadata

ROLES = ("learner", "instructor", "content_owner", "admin")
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
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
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
