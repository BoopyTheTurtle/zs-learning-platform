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
    search_candidates: int = 20  # per ranker, before fusion
    # Latvian inflects heavily and Postgres ships no Latvian stemmer, so keyword search matches
    # the first N letters of each query word as a prefix.
    stem_length: int = 5
    # What a query is classed as when the gateway decides where it may go. Learner free text
    # stays on the local model (SEC-23): the default is `restricted`. A showcase operator who
    # scripts the questions sets `public` (ADR-0014).
    query_classification: Literal["public", "internal", "restricted"] = "restricted"

    # Answers. The model only picks quotes, so the answer is short. The budget leaves room for
    # hidden reasoning on a reasoning model: one that spends 900 tokens thinking has used 897 on
    # it before (finish reason `length`, the answer is refused, never shown).
    answer_top_k: int = 5
    answer_max_tokens: int = 1536
    # Unset by default: a local model that cannot think rejects the option (HTTP 400), and the
    # gateway applies its own default. Set `low` for a hosted reasoning model.
    answer_reasoning_effort: Literal["none", "low", "medium", "high"] | None = None
    # A passage counts as related when it shares a content word with the question or its
    # dense similarity reaches this value. Tune it on the eval set for the embedding in use.
    answer_min_similarity: float = 0.5
    # Comma-separated extra words that mark a question as medic level (the content owner and the
    # medical reviewer extend the built-in list).
    blocked_terms: str = ""

    # Audit events leave the service through a sink chosen by name. `log` writes one JSON
    # line; a sink that reports to core's audit log replaces it by configuration.
    audit_sink: str = "log"
    # Core owns the audit log and the AI switch. Knowledge reaches both through its contract.
    core_url: str = "http://core:8001"
    core_timeout_s: float = 3.0
    ai_switch_cache_s: float = 5.0

    # Ingestion. Each adapter is chosen by name, so a ClamAV or S3-compatible adapter drops in
    # by configuration (principle 3).
    scanner: str = "eicar-stub"
    blob_store: str = "local"
    blob_dir: str = "/var/lib/knowledge/blobs"
    max_upload_bytes: int = 25 * 1024 * 1024
    # DOCX and PPTX carry embedded images (a slide deck of 20 slides runs to 50 MB), so they get
    # a higher limit. The ZIP budget below still bounds what unpacking may cost, and extraction
    # reads only the XML parts, never the images.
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

    # OCR (DOC-01, DOC-03): a scanned PDF has no usable text layer, so an engine reads its page
    # images. The engine is an adapter chosen by name and runs inside this container with no
    # network (principles 3 and 5). `off` refuses a scan with `no_text`, as before OCR existed;
    # the image that installs an engine switches it on. Every engine and its language data
    # need a row in docs/models/register.md first (ADR-0013).
    ocr_engine: str = "off"
    ocr_command: str = ""  # the engine's binary; empty takes the adapter's default
    ocr_languages: str = "lv,en"  # ISO 639-1 codes; the adapter maps them to the engine's own
    ocr_data_dir: str = ""  # the engine's language data; empty takes the engine's default
    ocr_min_chars_per_page: int = 50  # a PDF with less text than this per page is a scan
    ocr_max_control_share: float = 0.01  # more control codes than this: a damaged text layer
    ocr_max_pages: int = 150
    ocr_page_timeout_s: float = 60.0
    ocr_timeout_s: float = 480.0  # the whole document; stays under the upload clients' timeout
    ocr_memory_mb: int = 2048  # address-space cap for the engine, where the OS supports it
    ocr_image_width: int = 2400  # pixels; near 290 dots per inch on an A4 page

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
