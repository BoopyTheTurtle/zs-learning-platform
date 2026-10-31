# Search query files, format version 1

Two YAML files hold the real-query acceptance set for search (AST-07, issue #97). `zs_eval search` reads them. They are separate from the synthetic gateway set (`cases.yaml`, `corpus.yaml`).

| File | Contents |
|---|---|
| `search_queries.yaml` | About 20 Latvian queries over the 16 TCCC decks. Drafts for the owner to correct. |
| `search_queries_pdf.yaml` | Empty. The owner adds queries for the longer PDFs. |

The decks and PDFs stay out of git. A query names where the answer sits; it carries no deck text.

```yaml
format_version: 1
set_id: zs-lv-search-tccc-decks
set_version: 1
queries:
  - id: tccc-01                    # unique across both files
    status: draft, unreviewed      # or: reviewed
    style: question                # question | keywords
    query: "..."                   # what a guardsman types
    expect:                        # a hit on any entry counts
      - document: "LV_3. modulis_CUF_2026.pptx"   # file name, file stem, or title
        pages: "9,13-14"           # page or slide numbers; ranges are inclusive
        aliases: ["..."]           # optional: exact titles to accept as this document
    evidence: "..."                # a pointer for the reviewer, not deck text
```

## Rules

- A query asks what a deck says. The expected answer is a pointer to a document and pages, never medical advice (principle 6).
- Phrase a query unlike the slide where natural, so it tests fuzzy search, not exact match. `style: keywords` is for short keyword queries.
- List several `expect` entries when the answer sits in more than one deck. The harness counts a hit on any of them.
- `pages` for a PowerPoint deck are slide numbers, counted from 1 in presentation order. The service gives one page per slide.
- The owner corrects the Latvian and the pages, then sets `status: reviewed`. `zs_eval search --only-reviewed` scores only those.

## How a result counts as a hit

A result is a hit when both hold:

1. Its `page` is in the entry's `pages`.
2. Its `document_title` names the entry's `document`.

The title match ignores case, diacritics, punctuation, the extension, the `LV_` prefix, the year, and the word `modulis`. It compares the module numbers (a double deck such as `12.-13.` has both) and the topic words. Topic words count by their first five letters, so a Latvian ending or a late typo does not break the match. Two names match when three quarters of the shorter topic appear in the longer one and the module numbers overlap, or one side has none.

So the file name, its stem, and the bulk tool's title ("TCCC modulis 10: Cirkulācija un asiņošanas kontrole") all match `LV_10. modulis_cirkulācja un asiņošanas kontrole_2026.pptx`. A title with no resemblance to the file name does not match; add it to `aliases`.
