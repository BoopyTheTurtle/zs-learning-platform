"""DOC-01, DOC-04, SEC-25: the bulk-ingest tool loads a folder through the upload route, which
publishes every version, skips what the service already holds, and publishes a version left in
review from before upload published only on request."""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.tools import bulk_ingest as tool
from tests import files
from tests.conftest import make_token
from tests.corpus import leave_in_review
from tests.pptx_files import make_pptx, shape, title

EN_PAGE = [
    "Massive hemorrhage control",
    "",
    "Apply a tourniquet high and tight on the limb when direct pressure does not stop the bleeding.",
    "Tighten the windlass until the bleeding stops and the distal pulse is gone.",
    "Note the time of application on the casualty card and keep the tourniquet visible.",
]


def pdf(heading: str = "Massive hemorrhage control") -> bytes:
    return files.make_pdf([[heading, *EN_PAGE[1:]]])


NO_TEXT_PDF = files.make_pdf([[]])


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "sources"
    root.mkdir()
    (root / "module-6-massive-hemorrhage-control-in-tfc-en.pdf").write_bytes(pdf())
    (root / "module-7-airway-management-in-tfc-cls-en.pdf").write_bytes(pdf("Airway management"))
    (root / "tccc-cls-skills-assessment-module-03-care-under-fire-en.pdf").write_bytes(
        pdf("Care under fire")
    )
    return root


def api_as(*roles, sub="owner1") -> tool.Api:
    token = make_token(sub, *roles, clearance="restricted")
    return tool.Api(TestClient(app), login=lambda: token)


def args_for(*argv: str):
    return tool.build_parser().parse_args(list(argv))


def run(*argv: str, api: tool.Api, answer: str = "y") -> tuple[int, str]:
    out = io.StringIO()
    code = tool.run(args_for(*argv), api=api, out=out, ask=lambda _prompt: answer)
    return code, out.getvalue()


def statuses(env) -> list[tuple[str, str]]:
    with env.engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT d.classification, v.status FROM documents d "
                "JOIN document_versions v ON v.document_id = d.id ORDER BY d.title"
            )
        )
        return [tuple(r) for r in rows]


# --- what the file name says ---


@pytest.mark.parametrize(
    ("name", "title", "doc_type"),
    [
        (
            "module1-principles-and-application-of-tccc-en.pdf",
            "TCCC module 1: Principles and application of TCCC",
            "course module",
        ),
        (
            "module-4-principles-and-application-of-tactical-field-care-en.pdf",
            "TCCC module 4: Principles and application of tactical field care",
            "course module",
        ),
        (
            "module-7-airway-management-in-tfc-cls-en.pdf",
            "TCCC module 7: Airway management in TFC CLS",
            "course module",
        ),
        (
            "tccc-cls-skills-assessment-module-03-care-under-fire-en (1).pdf",
            "TCCC CLS skills assessment, module 3: Care under fire",
            "skills assessment",
        ),
        ("TCCC guidelines.pdf", "TCCC guidelines", "document"),
        ("Dienesta_kārtība.docx", "Dienesta kārtība", "document"),
    ],
)
def test_doc01_the_title_and_type_come_from_the_file_name(name, title, doc_type):
    meta = tool.derive_meta(Path(name))
    assert (meta.title, meta.doc_type, meta.language) == (title, doc_type, "en")


@pytest.mark.parametrize(
    ("name", "title"),
    [
        (
            "LV_10. modulis_cirkulācja un asiņošanas kontrole_2026.pptx",
            "TCCC modulis 10: Cirkulācija un asiņošanas kontrole",
        ),
        ("LV_1. modulis_TCCC principi_2026.pptx", "TCCC modulis 1: TCCC principi"),
        ("LV_3. modulis_CUF_2026.pptx", "TCCC modulis 3: CUF"),
        ("LV_9. modulis_šoka atpazīšana_2026.pptx", "TCCC modulis 9: Šoka atpazīšana"),
        (
            "LV_7. modulis_elpceļu_nodrošināšana_2026.pptx",
            "TCCC modulis 7: Elpceļu nodrošināšana",
        ),
        (
            "LV_12.-13. modulis_galvas un acs ievainojumi.pptx",
            "TCCC moduļi 12–13: Galvas un acs ievainojumi",
        ),
        (
            "LV_15.-16. modulis_brūču un apdegumu aprūpe_2026.pptx",
            "TCCC moduļi 15–16: Brūču un apdegumu aprūpe",
        ),
        (
            "LV_19.-20. modulis_pirmsevakuācijas un evakuācijas procedūras-2026.pptx",
            "TCCC moduļi 19–20: Pirmsevakuācijas un evakuācijas procedūras",
        ),
    ],
)
def test_doc01_latvian_deck_names_give_latvian_module_titles(name, title):
    meta = tool.derive_meta(Path(name))
    assert (meta.title, meta.doc_type, meta.language) == (title, "course module", "lv")


def test_doc01_include_limits_the_run_to_matching_names(tmp_path, upload_env):
    root = tmp_path / "mixed"
    (root / "EN").mkdir(parents=True)
    (root / "EN" / "module-1-airway-en.pdf").write_bytes(pdf("Airway"))
    (root / "LV_1. modulis_žņaugi_2026.pptx").write_bytes(make_pptx([[title("Žņaugs")]]))
    code, output = run(
        "--as", "owner1", "ingest", str(root), "--include", "*.PPTX", api=api_as("content_owner")
    )
    assert code == 0, output
    assert "1 ingested" in output and "1 unsupported files left alone" in output
    assert "module-1-airway" not in output


def test_doc01_a_language_suffix_overrides_the_default():
    assert tool.derive_meta(Path("kurss-lv.pdf"), "en").language == "lv"
    assert tool.derive_meta(Path("kurss.pdf"), "lv").language == "lv"


def test_doc01_identical_files_collapse_to_the_one_without_a_copy_marker(tmp_path):
    (tmp_path / "a (1).pdf").write_bytes(pdf())
    (tmp_path / "a.pdf").write_bytes(pdf())
    (tmp_path / "b.pdf").write_bytes(pdf("Other"))
    (tmp_path / "notes.xlsx").write_bytes(b"x")
    sources, ignored = tool.collect(tmp_path, "en")
    assert ignored == 1
    by_name = {s.path.name: s for s in sources}
    assert by_name["a.pdf"].duplicate_of is None
    assert by_name["a (1).pdf"].duplicate_of == tmp_path / "a.pdf"
    assert by_name["b.pdf"].duplicate_of is None


# --- ingest ---


def test_doc01_latvian_decks_are_published_as_latvian_public_course_modules(tmp_path, upload_env):
    root = tmp_path / "decks"
    root.mkdir()
    deck = make_pptx([[title("Žņaugs"), shape("Žņaugu uzliek virs brūces.")]])
    (root / "LV_5. modulis_žņaugi_2026.pptx").write_bytes(deck)
    (root / "LV_12.-13. modulis_galvas un acs ievainojumi.pptx").write_bytes(
        make_pptx([[title("Galva"), shape("Pārbauda zīlītes.")]])
    )
    code, output = run("--as", "owner1", "ingest", str(root), api=api_as("content_owner"))
    assert code == 0, output
    assert "2 ingested" in output
    assert statuses(upload_env) == [("public", "published")] * 2
    with upload_env.engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT d.title, d.language, v.format, v.page_count FROM documents d "
                "JOIN document_versions v ON v.document_id = d.id ORDER BY d.title"
            )
        ).all()
    assert {tuple(r) for r in rows} == {
        ("TCCC modulis 5: Žņaugi", "lv", "pptx", 1),
        ("TCCC moduļi 12–13: Galvas un acs ievainojumi", "lv", "pptx", 1),
    }


def test_doc01_every_file_is_published_with_chunks_and_a_derived_title(folder, upload_env):
    code, output = run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    assert code == 0, output
    assert "3 ingested" in output
    assert statuses(upload_env) == [("public", "published")] * 3
    with upload_env.engine.connect() as conn:
        titles = conn.execute(text("SELECT title FROM documents ORDER BY title")).scalars().all()
        chunks = conn.execute(text("SELECT count(*) FROM chunks")).scalar_one()
        languages = conn.execute(text("SELECT DISTINCT language FROM documents")).scalars().all()
    assert titles == [
        "TCCC CLS skills assessment, module 3: Care under fire",
        "TCCC module 6: Massive hemorrhage control in TFC",
        "TCCC module 7: Airway management in TFC CLS",
    ]
    assert languages == ["en"]
    assert chunks >= 3


def test_doc04_the_classification_flag_sets_every_documents_level(folder, upload_env):
    code, _ = run(
        "--as", "owner1", "ingest", str(folder), "--classification", "internal",
        api=api_as("content_owner"),
    )  # fmt: skip
    assert code == 0
    assert statuses(upload_env) == [("internal", "published")] * 3


def test_doc01_a_second_run_uploads_nothing(folder, upload_env):
    api = api_as("content_owner")
    run("--as", "owner1", "ingest", str(folder), api=api)
    code, output = run("--as", "owner1", "ingest", str(folder), api=api)
    assert code == 0
    assert "3 skipped" in output and "already uploaded (published)" in output
    assert len(statuses(upload_env)) == 3


def test_doc01_a_file_added_later_is_the_only_one_uploaded(folder, upload_env):
    api = api_as("content_owner")
    run("--as", "owner1", "ingest", str(folder), api=api)
    (folder / "module-8-respiration-en.pdf").write_bytes(pdf("Respiration"))
    code, output = run("--as", "owner1", "ingest", str(folder), api=api)
    assert code == 0
    assert "1 ingested" in output and "3 skipped" in output
    assert len(statuses(upload_env)) == 4


def test_doc01_a_byte_duplicate_in_the_folder_is_reported_not_uploaded(folder, upload_env):
    original = folder / "tccc-cls-skills-assessment-module-03-care-under-fire-en.pdf"
    (folder / "tccc-cls-skills-assessment-module-03-care-under-fire-en (1).pdf").write_bytes(
        original.read_bytes()
    )
    code, output = run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    assert code == 0
    assert "same bytes as tccc-cls-skills-assessment-module-03-care-under-fire-en.pdf" in output
    assert len(statuses(upload_env)) == 3


def test_doc01_a_file_the_service_rejects_fails_the_run_but_not_the_others(folder, upload_env):
    (folder / "scanned-slides.pdf").write_bytes(NO_TEXT_PDF)
    code, output = run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    assert code == tool.EXIT_FAILED
    assert "3 ingested" in output and "1 failed" in output
    assert "no_text" in output
    # The rejected file stays as a failed version, never published.
    assert sorted(s for _, s in statuses(upload_env)) == ["published"] * 3 + ["scanned"]


def test_doc01_a_dry_run_uploads_nothing(folder, upload_env):
    code, output = run(
        "--as", "owner1", "ingest", str(folder), "--dry-run", api=api_as("content_owner")
    )
    assert code == 0
    assert "3 would-ingest" in output
    assert statuses(upload_env) == []


def test_doc01_a_missing_folder_or_an_empty_one_is_a_setup_error(tmp_path, upload_env):
    api = api_as("content_owner")
    assert run("--as", "owner1", "ingest", str(tmp_path / "nope"), api=api)[0] == tool.EXIT_SETUP
    assert run("--as", "owner1", "ingest", str(tmp_path), api=api)[0] == tool.EXIT_SETUP


def test_doc01_a_role_that_may_not_manage_documents_stops_the_run(folder, upload_env):
    code, _ = run("--as", "learner1", "ingest", str(folder), api=api_as("learner"))
    assert code == tool.EXIT_SETUP
    assert statuses(upload_env) == []


def test_doc01_the_json_report_lists_ids_and_hashes(folder, upload_env, tmp_path):
    report = tmp_path / "report.json"
    run("--as", "owner1", "ingest", str(folder), "--json", str(report), api=api_as("content_owner"))
    import json

    rows = json.loads(report.read_text(encoding="utf-8"))
    assert len(rows) == 3
    assert all(r["result"] == "ingested" and r["document_id"] and r["sha256"] for r in rows)


def test_a_rejected_token_triggers_one_new_login(folder, upload_env):
    good = make_token("owner1", "content_owner", clearance="restricted")
    tokens = iter(["not-a-token", good])
    logins = []

    def login():
        logins.append(1)
        return next(tokens)

    api = tool.Api(TestClient(app), login=login)
    code, _ = run("--as", "owner1", "ingest", str(folder), api=api)
    assert code == 0
    assert len(logins) == 2


# --- human control: approve-pending publishes what waits in review, when asked ---


def waiting(env):
    """Ingest the folder, then put every version back in review, as before upload published."""
    leave_in_review(env)
    env.sink.events.clear()


def test_sec25_ingest_publishes_under_the_uploaders_login_and_audits_it(folder, index_env):
    run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    assert statuses(index_env) == [("public", "published")] * 3
    assert index_env.sink.actions() == ["version.upload"] * 3
    assert {e.actor for e in index_env.sink.events} == {"owner1"}


def test_sec25_approve_pending_goes_through_the_endpoint_and_audits_the_curator(folder, index_env):
    run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    waiting(index_env)
    code, output = run("--as", "owner1", "approve-pending", "--yes", api=api_as("content_owner"))
    assert code == 0, output
    assert "3 approved" in output
    assert statuses(index_env) == [("public", "published")] * 3
    assert index_env.sink.actions() == ["version.upload"] * 3
    assert {e.actor for e in index_env.sink.events} == {"owner1"}


def test_approve_pending_asks_first_and_a_no_approves_nothing(folder, index_env):
    run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    waiting(index_env)
    code, output = run("--as", "owner1", "approve-pending", api=api_as("content_owner"), answer="n")
    assert code == 0
    assert "Cancelled" in output
    assert statuses(index_env) == [("public", "processed")] * 3
    assert index_env.sink.events == []


def test_approve_pending_dry_run_and_match_narrow_the_set(folder, index_env):
    run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    waiting(index_env)
    api = api_as("content_owner")
    code, output = run("--as", "owner1", "approve-pending", "--dry-run", api=api)
    assert code == 0 and "3 versions wait in review" in output
    assert index_env.sink.events == []
    code, output = run("--as", "owner1", "approve-pending", "--yes", "--match", "airway", api=api)
    assert code == 0 and "1 approved" in output
    assert sorted(s for _, s in statuses(index_env)) == ["processed", "processed", "published"]


def test_approve_pending_with_a_role_that_may_not_approve_fails_and_approves_nothing(
    folder, index_env
):
    run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    waiting(index_env)
    code, output = run(
        "--as", "instr1", "approve-pending", "--yes", api=api_as("instructor", sub="instr1")
    )
    assert code == tool.EXIT_FAILED
    assert "role_not_permitted" in output
    assert statuses(index_env) == [("public", "processed")] * 3


def test_approve_pending_with_nothing_waiting_succeeds(folder, index_env):
    run("--as", "owner1", "ingest", str(folder), api=api_as("content_owner"))
    code, output = run("--as", "owner1", "approve-pending", "--yes", api=api_as("content_owner"))
    assert code == 0
    assert "Nothing is waiting" in output


def test_doc01_latvian_titles_print_on_a_console_that_lacks_their_letters(monkeypatch):
    console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr("sys.stdout", console)
    tool.utf8_streams()
    print("Cirkulācija un asiņošanas kontrole")
    console.flush()
    assert console.buffer.getvalue().decode("utf-8").startswith("Cirkulācija")
