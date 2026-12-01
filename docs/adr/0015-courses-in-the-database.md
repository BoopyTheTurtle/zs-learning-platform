# ADR-0015: Courses live in the database and are created in the app

Status: accepted, 2026-10-29. Supersedes [ADR-0010](0010-content-as-code.md).

## Context

ADR-0010 kept course content as files in git, with the merge as the approval. That suited one hand-written lesson and a team fluent in git. It cannot deliver what the owner now asks for: instructors create courses, modules, and tests in the app; premade courses arrive as the customer's slide decks; the AI drafts mini tests; and content writers need no git. ADR-0010 itself named an in-app editor as later work.

## Decision

- **Where.** Courses, modules, questions, tests, and attempts live in `core`'s database. Instructors create and edit them in the app.
- **A module is a source document.** It links to a document in `knowledge` by id, through the knowledge contract. For a deck, the slides are the lesson and nothing is rewritten. Each module ends with a test; a course may end with a final test.
- **Questions.** A question has a status (`draft` or `approved`), a version, and a source (document, page). A free-text question carries expected points and names its grader, `ai` or `human`. Only approved questions reach learners. Editing an approved question returns it to `draft`.
- **Approval.** The content owner approves a course's publication and every AI-drafted question in the app. Each approval writes an audit event with actor, target, and time. That event replaces the merge as the approval event.
- **AI drafts only.** The AI drafts questions as proposals ([ADR-0003](0003-ai-reads-humans-write.md)), each citing its source page. It never approves, publishes, or edits an approved question.
- **Seeding.** The TCCC course comes from an idempotent seed script over the deck documents already in `knowledge`.
- **Retirement.** The `content/` loader, the lesson file, and the file validator leave with ticket #99.

## Consequences

- The seven-block lesson template (LRN-10) and the lesson-level rules R1 and R2 lose their basis. LRN-09, LRN-10, LRN-11, CNT-01, CNT-02, and CNT-03 change.
- Content review loses git diffs and CODEOWNERS. Question version history and the audit log take their place.
- Old answers keep the question version they answered (CNT-05).
- `core` never reads `knowledge`'s tables; it validates and shows documents through the knowledge contract.
- A later export to open formats, files included, keeps PRN-05 (exit) and could bring back reviewable diffs.

## Amendment, 2026-12-02: a module may cover a page range (#241)

- **A module covers pages.** A module links to a document and, optionally, to the pages `first_page` to `last_page` of it. Without a range it covers the whole document. One long document becomes several modules; modules may overlap.
- **The range binds.** The slide viewer shows the module's pages only. Slide progress counts them, so a module completes on its own pages; a slide viewed outside a changed range no longer counts. Drafting reads the range only, and a question whose source cites a page outside it is refused (hand-written) or dropped (AI-drafted). A problem report or a tutor question about a page outside the range answers 422.
- **Who and when.** Only the course owner or a content owner sets or clears a range, and only while the course is a draft (ADR-0015, #305). A question already filed with a source outside a changed range stays as it is.
- **Knowledge.** Core reaches the document through the knowledge contract, which scopes an answer by document and one page, not by range. The module's tutor therefore asks per page, inside the range.
