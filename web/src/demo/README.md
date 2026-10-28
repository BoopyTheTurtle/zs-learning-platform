# TCCC/CLS clickable prototype (`/demo`)

A clickable, Latvian-first prototype of the refresher-training experience. It runs on simulated services in the browser and needs no sign-in, so it works with the backend down. Open `/demo` and follow the 3-minute demo path on the landing page.

| Role | Route | Screens |
|---|---|---|
| Guardsman (mobile, 390×844) | `/demo/m` | onboarding with a five-question baseline, home, scenario, feedback, AI tutor, weak topics, progress, reference library |
| Instructor | `/demo/instruktors` | review queue (approve, request changes, reject, publish), content, error analytics, audit log |
| Commander | `/demo/komandieris` | unit readiness, squads, trend, person-level status behind a logged gate |
| Pilot evaluation | `/demo/pilots` | demo figures and an empty "measured" view, kept apart |

## Content rules

- Every answer key and quote comes from an official LV TCCC module (2026) and names its module and slide. The decisions mirror the draft question bank in `content/module-01/questions/1.4.yaml`. Distractor options are illustrative.
- Nothing is approved yet, so every answer shows "gaida instruktora apstiprinājumu", and the approved-explanation slot shows a placeholder.
- Module 5 was not supplied; the UI marks it unavailable. The 9-Line rows are outside modules 1–8 and stay empty.
- The AI tutor only quotes passages and names their source. It refuses medic-level questions and anything without a source, and offers a hand-over to an instructor.

## Replacing the simulation

`api.ts` is the only data layer. Each function names the endpoint that replaces it (`contracts/core.openapi.yaml`, `contracts/knowledge.openapi.yaml`). Functions marked "Proposed" need a contract change first: profile, attempts, request-changes, publish, learner questions, and the commander and pilot analytics.

State lives in `localStorage` on this device (`zs.demo.v1`); the landing page buttons reset it.

## Not done yet

- Strings are inline Latvian, not in `locales/lv.json` and `en.json`.
- Offline mode, sync, roles, and audit are simulated and marked "Simulēts" in the UI.
