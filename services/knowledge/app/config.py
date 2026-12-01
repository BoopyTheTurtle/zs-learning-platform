from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.ingestion.zipguard import ZipBudget

# Values that ship in the repo or in `.env.example`. Any deployment that is not `dev` refuses them.
KNOWN_DEFAULT_SECRETS = frozenset({"dev-only-secret-change-me-0123456789"})
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KNOWLEDGE_", env_file=".env", extra="ignore")

    # `prod` unless KNOWLEDGE_ENV says `dev`: a forgotten variable fails safe.
    env: Literal["dev", "prod"] = "prod"

    # Ingestion and approval connect read-write; the retrieval path connects read-only
    # (ADR-0003). Both URLs stay empty until the database layer lands.
    database_url_rw: str = ""
    database_url_ai_ro: str = ""

    gateway_url: str = "http://ai-gateway:8003"
    # Local CPU inference loads and runs slowly, so the wait is long.
    gateway_timeout_s: float = 300.0

    # Indexing and search. Model names stay in the gateway: the service records the embedding
    # model the gateway reports and filters on it (principle 3).
    embed_batch_size: int = 16
    # The length of every vector the configured embedding model returns. Each embedding model
    # gets its own table with a column of this fixed size and an approximate index (#253). A
    # vector of another length is refused, never cut or padded. No default: the operator sets
    # the size of the model the gateway serves. 2000 is the most the index takes.
    embedding_dimensions: int = Field(ge=1, le=2000)
    search_candidates: int = 20  # per ranker, before fusion
    # How many candidates the approximate index examines per dense search (pgvector's
    # `hnsw.ef_search`, 1 to 1000). More finds more of the true nearest chunks and takes longer.
    search_ef: int = Field(default=100, ge=1, le=1000)
    # What a query is classed as when the gateway decides where it may go. Learner free text
    # stays on the local model (SEC-23): the default is `restricted`. A showcase operator who
    # scripts the questions sets `public` (ADR-0014).
    query_classification: Literal["public", "internal", "restricted"] = "restricted"

    # Answers. The model only picks quotes, so the answer is short. The budget leaves room for
    # hidden reasoning on a reasoning model: one that spends 900 tokens thinking has used 897 on
    # it before (finish reason `length`, the answer is refused, never shown).
    # How many passages the answer route hands to the model, and how many characters of text
    # they and their neighbours may hold together (#266). Passages come first, best first; a
    # neighbour (the previous or next chunk of a passage's section) joins only while the budget
    # has room. A small local model wants less of both, a large hosted one can read more.
    answer_top_k: int = 12
    answer_context_chars: int = 20000
    answer_max_tokens: int = 1536
    # Explanation mode (documents that are not safety-critical): the model writes its quotes and
    # then up to five sentences, so it needs more room. The call gets the larger of the two
    # budgets, so raising `answer_max_tokens` for a reasoning model never shrinks this one.
    answer_explanation_max_tokens: int = 2560
    # Unset by default: a local model that cannot think rejects the option (HTTP 400), and the
    # gateway applies its own default. Set `low` for a hosted reasoning model.
    answer_reasoning_effort: Literal["none", "low", "medium", "high"] | None = None
    # A passage counts as related when it shares a content word with the question or its
    # dense similarity reaches this value. Tune it on the eval set for the embedding in use.
    answer_min_similarity: float = 0.5
    # Comma-separated extra words that mark a question as medic level (the content owner and the
    # medical reviewer extend the built-in list).
    blocked_terms: str = ""

    # Outcomes (#247, SEC-23, SEC-28). Each answer leaves one outcome with no user ID. The text of
    # the question is kept only while `query_classification` is `restricted` (a closed deployment,
    # where the text stays on the local model) or for a demo account. Rows older than the
    # retention time are deleted. A rating needs an outcome younger than the rating window.
    # Limits per person per minute (NFR-10, #255). Over a limit the route answers 429 with
    # `Retry-After`, before it retrieves or calls a model. Counted per process.
    search_rate_per_minute: int = Field(default=30, ge=1)
    answer_rate_per_minute: int = Field(default=10, ge=1)

    outcome_retention_days: int = Field(default=90, ge=1)
    rating_window_days: int = Field(default=7, ge=1)

    # Audit events leave the service through a sink chosen by name. `log` writes one JSON
    # line; a sink that reports to core's audit log replaces it by configuration.
    audit_sink: str = "log"
    # Core owns the audit log and the AI switch. Knowledge reaches both through its contract.
    core_url: str = "http://core:8001"
    core_timeout_s: float = 3.0
    ai_switch_cache_s: float = 5.0
    # How long a user's access-changed stamp is kept before core is asked again (#252). A removed
    # member keeps access for at most this long; core unreachable fails closed.
    access_stamp_cache_s: float = Field(default=2.0, ge=0)

    # Ingestion. Each adapter is chosen by name, so a ClamAV or S3-compatible adapter drops in
    # by configuration (principle 3).
    scanner: str = "eicar-stub"
    blob_store: str = "local"
    blob_dir: str = "/var/lib/knowledge/blobs"
    max_upload_bytes: int = 25 * 1024 * 1024
    # DOCX and PPTX carry embedded images (a slide deck of 20 slides runs to 50 MB), so they get
    # a higher limit. The ZIP budget below still bounds what unpacking may cost, and extraction
    # reads only the XML parts, never the images. The edge server in front holds the same
    # ceiling plus the form overhead (KNOWLEDGE_BODY_LIMIT_BYTES in web/Dockerfile): raise both
    # together, or the edge rejects a file this service accepts.
    max_upload_bytes_office: int = 100 * 1024 * 1024
    # One budget for every ZIP container: total unpacked size, member count, compression ratio.
    zip_max_uncompressed_bytes: int = 200 * 1024 * 1024
    zip_max_members: int = 2000
    zip_max_ratio: float = 200.0
    # Extraction runs in a child process under a wall-clock limit, so a hostile file cannot
    # stall the service. Zero disables the child (tests and debugging only).
    extract_timeout_s: float = 30.0
    extract_memory_mb: int = 1024  # address-space cap for the child, where the OS supports it
    max_units: int = 50_000  # headings and paragraphs per document

    # Background ingestion (#254). An upload stores the file and returns; a worker thread in this
    # service runs the stages. It looks for queued work every `ingest_poll_s` seconds (an upload
    # wakes it at once). A job that stays `running` longer than `ingest_lease_s` seconds lost its
    # worker (a restart, a crash): it returns to the queue, and after `ingest_max_attempts` claims
    # it fails with a retry offered, so no job stays stuck. Turn the worker off only in tests.
    ingest_worker_enabled: bool = True
    ingest_poll_s: float = Field(default=2.0, gt=0)
    ingest_lease_s: int = Field(default=1800, ge=1)
    ingest_max_attempts: int = Field(default=3, ge=1)

    # Rendering (DOC-11): every document becomes a PDF and one image per page. LibreOffice
    # converts PPTX, DOCX, TXT, and HTML inside this container with no network; pdfium draws the
    # pages. Both run in child processes under a wall-clock limit and an address-space cap.
    # Turn it off only in tests that do not need pages.
    render_enabled: bool = True
    render_soffice: str = "soffice"
    render_convert_timeout_s: float = 120.0
    render_convert_memory_mb: int = 4096  # LibreOffice reserves far more address space than it uses
    render_raster_timeout_s: float = 120.0
    render_raster_memory_mb: int = 2048
    render_image_width: int = 1600  # pixels; a 16:9 slide comes out 1600 by 900

    def upload_ceiling(self) -> int:
        """The largest body any upload may have; per-format limits apply after type detection."""
        return max(self.max_upload_bytes, self.max_upload_bytes_office)

    def zip_budget(self) -> ZipBudget:
        return ZipBudget(self.zip_max_uncompressed_bytes, self.zip_max_members, self.zip_max_ratio)

    jwt_secret: str = Field(
        default="dev-only-secret-change-me-0123456789",
        validation_alias="JWT_SECRET",
    )

    @field_validator("answer_reasoning_effort", mode="before")
    @classmethod
    def _empty_effort_means_unset(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _refuse_known_secrets_outside_dev(self) -> "Settings":
        if self.env != "dev" and (
            self.jwt_secret in KNOWN_DEFAULT_SECRETS or len(self.jwt_secret) < MIN_SECRET_LENGTH
        ):
            raise ValueError(
                f"JWT_SECRET must be a private value of {MIN_SECRET_LENGTH}+ characters "
                "when KNOWLEDGE_ENV is not dev"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
