# content/

Approved course content as text files ([ADR-0010](../docs/adr/0010-content-as-code.md), [spec 7.1](../docs/spec/SPEC.md)). The content owner approves every change here; CODEOWNERS enforces it.

```
content/
  glossary.yaml            approved LV-EN terms
  sources/                 approved source documents as text, with section IDs
  module-01/
    lessons/1.4-care-under-fire.md
    questions/1.4.yaml
    scenarios/forest-road.yaml
    images/
```

## Rules

- Public TCCC material only. Check each source's reuse rights first.
- No real names, units, places, or call signs.
- Every question and lesson has a `source` (document, date, section) and a `status` of `draft` or `approved`. Only `approved` reaches learners.
- Tag medic-level material `tier: medic`; it is never taught as a CLS action.
- Write nothing medical from memory. The 2026 guidelines win over the 2020 slides.
- Code authors do not edit wording or answers here; content authors do not edit code.

## Question format

```yaml
- id: q-1.4-03                  # never changes, even if the text does
  lesson: "1.4"
  objective: ELO-03
  type: single_choice           # single_choice | multiple_choice | true_false | order | tap_on_picture | match_pairs | short_situation
  critical: true
  tier: CLS                     # CLS | medic
  status: draft                 # draft | approved
  version: 1
  source: {doc: "TCCC Guidelines", date: "2026-05-01", section: "CUF 6"}
  image: images/leg-wound-below-knee.png    # optional
  text:   {lv: "<approved Latvian text>", en: "<English text>"}
  answer: {zone: above_wound_over_uniform}
  explanation: {lv: "<approved Latvian text>", en: "<English text>"}
  topics: [cuf-tourniquet]      # weak-topic tracking and scenarios
```

The automatic format check (ticket) fails the PR on a missing source, bad ID, or term missing from `glossary.yaml`.
