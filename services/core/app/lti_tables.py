"""Tables of the LTI 1.3 tool (#257). The migration `lti_launch` creates them,
`lti_grade_return` those of grade return (#260), and `lti_roster_sync` adds the roster columns
(#261).

No column holds a name or an e-mail address (ADR-0012). `lti_identities` keeps the platform's
issuer and subject, which is all core knows about where a launched user came from.
"""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.db import SCHEMA, metadata

# One login initiation: the state core sent to the platform (as a hash) and the nonce the id
# token must carry. `used_at` makes the nonce single-use.
lti_states = Table(
    "lti_states",
    metadata,
    Column("state_hash", Text, primary_key=True),
    Column("nonce", Text, nullable=False),
    Column("registration_id", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
)

# The origin of a launched user: the registration that first saw it, and the platform's issuer
# and subject. One issuer and subject is one user.
lti_identities = Table(
    "lti_identities",
    metadata,
    Column("user_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), primary_key=True),
    Column("registration_id", Text, nullable=False),
    Column("issuer", Text, nullable=False),
    Column("subject", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("issuer", "subject", name="uq_lti_identities_issuer_subject"),
)

# The platform's course (the LTI context) of a registration, and the group it maps to. The roster
# sync (#261) keeps the course's roster service and the times of its tries here.
lti_contexts = Table(
    "lti_contexts",
    metadata,
    Column(
        "group_id", Text, ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("registration_id", Text, nullable=False),
    Column("context_id", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("memberships_url", Text),  # the roster service a launch named; null: none
    Column("sync_requested", Boolean, nullable=False, server_default=false()),
    Column("sync_tried_at", DateTime(timezone=True)),
    Column("synced_at", DateTime(timezone=True)),
    UniqueConstraint("registration_id", "context_id", name="uq_lti_contexts_registration_context"),
)

# A verified launch waiting for the web app: a single-use code (as a hash), valid 60 seconds.
lti_launch_codes = Table(
    "lti_launch_codes",
    metadata,
    Column("code_hash", Text, primary_key=True),
    Column("user_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), nullable=False),
    Column("launch", JSONB, nullable=False),  # the contract's `LtiLaunchContext`
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
)

# A deep-linking request, kept for the response that ticket #259 builds.
lti_deep_link_requests = Table(
    "lti_deep_link_requests",
    metadata,
    Column("id", UUID(as_uuid=False), primary_key=True),
    Column("user_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), nullable=False),
    Column("registration_id", Text, nullable=False),
    Column("deployment_id", Text, nullable=False),
    Column("return_url", Text, nullable=False),
    Column("data", Text),  # the platform's opaque value, sent back unchanged
    Column("accept_multiple", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("used_at", DateTime(timezone=True)),
)

# The grade-service endpoint a launch named for one resource link and one of our tests (#260):
# where scores of that test go. `group_id` is the group of the launch's context.
lti_line_items = Table(
    "lti_line_items",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("registration_id", Text, nullable=False),
    Column("group_id", Text, ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE")),
    Column("resource_link_id", Text, nullable=False),
    Column("test_id", UUID(as_uuid=True), nullable=False),
    Column("lineitems_url", Text),
    Column("lineitem_url", Text),
    Column("scopes", JSONB, nullable=False),  # a list of scope URIs
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint(
        "registration_id", "resource_link_id", "test_id", name="uq_lti_line_items_link_test"
    ),
)

# The outbox of grade return (#260): one score core has to post, or has posted. A post that is
# still `pending` takes a newer score in place (`revision` counts those changes); after `sent`
# or `failed` a newer score is a new row.
lti_grade_posts = Table(
    "lti_grade_posts",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column(
        "line_item_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.lti_line_items.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "attempt_id",
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.learning_test_attempts.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("test_id", UUID(as_uuid=True), nullable=False),
    Column(
        "learner_id", Text, ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"), nullable=False
    ),
    Column("group_id", Text, ForeignKey(f"{SCHEMA}.groups.id", ondelete="CASCADE")),
    Column("score_percent", Integer),  # null while the attempt awaits review
    Column("grading_progress", Text, nullable=False),  # 'Pending' or 'FullyGraded'
    Column("revision", Integer, nullable=False, server_default="0"),
    Column("state", Text, nullable=False, server_default="pending"),  # pending, sent, failed
    Column("tries", Integer, nullable=False, server_default="0"),
    Column("next_try_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("last_tried_at", DateTime(timezone=True)),
    Column("last_error", Text),  # a code of the contract's `LtiGradePost.last_error`
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("sent_at", DateTime(timezone=True)),
)
