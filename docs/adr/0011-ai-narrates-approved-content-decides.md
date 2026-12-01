# ADR-0011: In safety-critical courses the AI narrates and approved content decides

Status: accepted, 2026-10-26

## Context

Wrong medical advice, from a model error, an outdated slide, or a bad translation, can reach a real casualty. Our spec also plans free-form grounded answers (UC2) and AI-drafted questions (UC3).

## Decision

A course flagged `safety_critical` limits the AI as follows.

- The AI writes scenario stories (place, time, weather, wound location) and nothing else.
- Decisions, answers, and explanations come from the approved question bank.
- Free-form questions get answers composed of quoted approved passages, with sources; the answer validator rejects anything else.
- The AI never authors questions, answers, or medical steps. Where AI-drafted questions are allowed, the content owner and a medical reviewer both approve them.
- A `tier` field (`CLS` or `medic`) and a blocked-terms list stop medic-level procedures and drug doses from appearing as learner actions.
- A rule-based validator checks every AI output and serves a pre-written fallback on failure.
- Scenario play is practice and never graded.

Courses without the flag keep the broader UC2 and UC3 behaviour of the spec, still behind proposals and human approval.

## Consequences

- We add a `medical_reviewer` role and a `safety_critical` course flag.
- Requirements AST-01, AUT-02, SCN-01 to SCN-05 carry these limits.
- The assistant answers less fluently in these courses; that is the trade for safety.

## Update, 2026-10-29: AI-drafted questions and AI grading in the TCCC prototype

The owner's decisions in issue #90 refine this ADR for the prototype.

- The AI may draft questions for the TCCC course as `draft` proposals, each with a source page. The content owner approves each one. The course keeps the `safety_critical` flag, so a medical-reviewer approval can switch on later. Until the customer names a reviewer, the owner approves alone and the course states that no medical review has taken place.
- The AI may grade free-text answers where the question allows it (PRN-08 as amended). Its reason quotes the source page, and a validator rejects a quote that does not appear on that page; the answer then goes to human review.
- Choice questions are unchanged: the explanation of a wrong answer quotes the approved explanation, and the AI writes none.

## Update, 2026-12-01: the medical reviewer is switched on (#244)

- In a safety-critical course an AI-drafted question reaches learners only when two different people approve the same version: a content owner and a user with the role `medical_reviewer`, in either order. An edit clears both approvals. A hand-written question keeps the one-approval rule.
- An administrator grants and removes the role; each change writes `user.access` and refuses older tokens. No LTI launch grants it. The role reads the questions that wait for it, approves, and rejects; it reads no learner data.
- A course's `medical_review` reads `approved` once every approved AI-drafted question of the course holds a medical approval of its current version.
- A module summary needs no medical reviewer: in a safety-critical course it consists of quotes from the approved source and no model sentence (#243).
