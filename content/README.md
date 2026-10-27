# content/

Approved course content as text files ([ADR-0010](../docs/adr/0010-content-as-code.md), [spec 7.1](../docs/spec/SPEC.md)). The content owner approves every change here; CODEOWNERS enforces it.

```
content/
  glossary.yaml            approved LV-EN terms
  course.yaml              the course
  sources/                 approved source documents as text, with section IDs
  module-01/
    module.yaml            the module and its topics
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

## Check your files

```bash
uv run --with pyyaml --with pydantic python scripts/validate_content.py
```

CI runs the same check on every PR. It fails on a missing source, a bad ID, a term missing from `glossary.yaml`, an approved item with a `<placeholder>` left in it, and the other rules below. Warnings (a picture file not added yet) do not fail a draft.

## Approval

`status: draft` is the default. To approve an item, the content owner changes it to `approved` and adds two fields, in the same PR:

```yaml
status: approved
approved_by: owner-id               # a pseudonymous ID, never a name
approved_at: 2026-10-28T09:30:00Z
```

The check demands both fields on an approved item and rejects them on a draft. It also demands that an approved item's parents (lesson, module, course) and glossary terms are approved, that no `<placeholder>` remains, and that the picture file exists. On merge, `core` loads the files and logs each newly approved version with these two fields. The audit log will record the same event.

A draft is loaded and kept but never shown to learners. Changing an approved item back to `draft` withdraws it at the next load; withdraw the items beneath it (a lesson's questions) in the same PR.

## Versions

Do not write a `version`. The loader numbers each item: 1 on first load, then one more each time the item's parsed content changes. Whitespace edits change nothing. The old version stays in the database, so a stored answer keeps pointing at the version it answered (CNT-05).

## IDs

| Item | Format | Example |
|---|---|---|
| Lesson | `<module number>.<n>` | `1.4` |
| Question | `q-<lesson>-<nn>`; never changes, even if the text does | `q-1.4-03` |
| Module | `module-<nn>`; the directory name | `module-01` |
| Course, topic, glossary term | lowercase words joined by hyphens | `care-under-fire` |
| Objective | `ELO-<nn>` | `ELO-03` |

A lesson file name starts with the lesson ID (`1.4-care-under-fire.md`). A question file is named for its lesson (`1.4.yaml`).

## Lesson format

Front matter, then one section per language (`# lv`, `# en`). Each section holds the same six blocks, each under a `##` heading. The seventh block, the source, comes from the front matter.

```markdown
---
id: "1.4"
module: module-01
topic: care-under-fire          # a topic listed in module.yaml
tier: CLS                       # CLS | medic
status: draft                   # draft | approved
title: {lv: "<approved Latvian text>", en: "<English text>"}
source: {doc: "TCCC Guidelines", date: "2026-05-01", section: "Care Under Fire 1-7"}
terms: [tourniquet, airway]     # glossary IDs this lesson uses
---

# lv
## key-point
## explanation
## steps          (numbered list, 1 to 7 items, one line each)
## picture        (one line: ![alt text](images/name.png))
## common-mistake
## remember

# en
(the same six blocks)
```

Blocks hold plain text. Latvian and English must have the same number of steps and the same picture path. Where the content owner has not supplied approved Latvian wording, write `<approved Latvian text>`. Do not translate medical terms yourself.

## Question format

```yaml
- id: q-1.4-03                  # never changes, even if the text does
  lesson: "1.4"
  objective: ELO-03
  type: tap_on_picture          # single_choice | multiple_choice | true_false | order | tap_on_picture | match_pairs | short_situation
  critical: true
  tier: CLS                     # CLS | medic
  status: draft                 # draft | approved
  source: {doc: "TCCC Guidelines", date: "2026-05-01", section: "Care Under Fire 6"}
  image: images/leg-wound-below-knee.png    # optional; required for tap_on_picture
  text:   {lv: "<approved Latvian text>", en: "<English text>"}
  options: []                   # {id, text: {lv, en}} for choice and order questions
  answer: {zone: above_wound_over_uniform}
  explanation: {lv: "<approved Latvian text>", en: "<English text>"}
  topics: [cuf-tourniquet]      # weak-topic tracking and scenarios
  terms: [tourniquet]           # glossary IDs this question uses
  blocks: [picture, steps]      # optional; lesson blocks this question tests
```

The answer shape depends on the type:

| Type | `options` | `answer` |
|---|---|---|
| `single_choice` | two or more | `{option: <option id>}` |
| `multiple_choice` | two or more | `{options: [<option id>, ...]}` |
| `true_false` | none | `{value: true}` or `{value: false}` |
| `order` | two or more (the items) | `{order: [<every option id>, in order]}` |
| `tap_on_picture` | the tap areas (see below); a draft may leave them out | `{zone: <option id>}` |
| `match_pairs`, `short_situation` | free | any mapping; the shape is fixed when the first one is written |

### Tap areas and tested blocks

Two optional fields serve the lesson test (issue #8, rules R1 and R2).

**Tap areas.** In a `tap_on_picture` question the options are the places a learner may tap. Each carries an `area`, a rectangle in percent of the picture (`x` and `y` from the top left; `w` and `h` its size; it must lie inside the picture). The option `text` is the area's label, read aloud by screen readers. The answer names the right option. An approved question needs two or more areas; a draft may wait.

```yaml
  options:
    - {id: above-wound, text: {lv: "<approved Latvian text>", en: "Above the wound"}, area: {x: 30, y: 10, w: 40, h: 25}}
    - {id: on-wound, text: {lv: "<approved Latvian text>", en: "On the wound"}, area: {x: 30, y: 40, w: 40, h: 20}}
  answer: {zone: above-wound}
```

**Tested blocks.** `blocks` lists the lesson blocks a question tests, from `key_point`, `explanation`, `steps`, `picture`, `common_mistake`, `remember`. After a miss the learner reads those blocks again (rule R2). A question without `blocks` sends the learner back to the whole lesson.

The lesson test serves `single_choice`, `true_false`, `order`, and `tap_on_picture`. Other types stay out of the test until a ticket adds them.

## Glossary

`glossary.yaml` lists `id`, `en`, `lv`, and `status` for each term. A lesson or question names the terms it uses in `terms:`. The check fails on an ID that is not in the glossary, and an approved item may use only approved terms.

## Files for the course and the module

`course.yaml` holds the course `id`, `title`, `safety_critical`, and `status` (ADR-0011). `module.yaml` holds the module `id`, `course`, `title`, `status`, and its `topics` (`id`, `title`). Topics share the module's status and approval.
