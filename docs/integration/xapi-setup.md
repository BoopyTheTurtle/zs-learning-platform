# xAPI statements: operator's guide

Core can tell a learning record store (LRS) what learners do (#263, INT-05, ADR-0012). It is off by default. With no endpoint set, core queues nothing and sends nothing.

## Settings

| Variable | Meaning |
|---|---|
| `CORE_XAPI_ENDPOINT` | The store's xAPI base URL, for example `https://lrs.example.org/xapi`. Empty: off |
| `CORE_XAPI_KEY`, `CORE_XAPI_SECRET` | The store's Basic credentials. Keep them out of git |
| `CORE_XAPI_ACTOR_SALT` | Keys the learner pseudonym. Required with an endpoint, 16+ characters. Never change it: one learner would become two |
| `CORE_XAPI_ACTOR_HOMEPAGE` | The account home page of every actor. Default `urn:zs:learner` |
| `CORE_XAPI_MAX_TRIES` | Failed tries before a statement is `failed`. Default 6 |

The worker's interval is `CORE_LTI_WORKER_INTERVAL_S` (default 60; 0 turns the loop off). The loop starts when a platform is registered or an endpoint is set.

## Which events go out

| Event | Verb | Object |
|---|---|---|
| Module viewed (the learner's first slide of it) | `http://id.tincanapi.com/verb/viewed` | `urn:zs:module:<id>` |
| Test attempt submitted | `http://adlnet.gov/expapi/verbs/completed` | `urn:zs:attempt:<id>`, parent `urn:zs:test:<id>` |
| Grade given to an answer (AI or human) | `http://adlnet.gov/expapi/verbs/scored` | `urn:zs:answer:<id>`, parent the attempt |
| Grade overridden by an instructor | `urn:zs:xapi:verb:overrode-grade` | `urn:zs:answer:<id>`, parent the attempt |

An attempt statement carries a score and a pass state only once the attempt is final. A grade statement carries the score and who evaluated it (`urn:zs:xapi:extension:evaluated-by`: `ai` or `human`).

These stay in: practice attempts and their answers, tutor conversations, and the rule-based grade of a choice answer. Practice and tutor traces serve the learner only (ADR-0012), and the attempt statement already carries the rule-based result.

## What a statement holds

The actor is an account: the home page above and a keyed hash (HMAC-SHA256) of the user's ID. A statement holds no name, no e-mail address, no answer text, and no question. Activities are opaque `urn:zs:` IDs.

## Outbox and retries

An event writes a statement to the table `xapi_outbox` in the transaction that made it. A store that is down never blocks a learner. The worker sends each row with `PUT /statements?statementId=<id>`, so a retry is safe. A failed try waits 1 minute, 5 minutes, 15 minutes, 1 hour, then 4 hours. After the last try the row is `failed` and stays for the operator to see. Run one pass by hand:

```bash
docker compose exec core uv run --no-dev python -m app.lti_worker xapi
```

## Closed mode

Core has no route to the internet in closed mode, and this feature adds none. The store is reachable only where the operator opens a route to it, for example a store on the same host attached to a network of the operator's overlay. `bash scripts/verify-closed-mode.sh` runs without an endpoint and still holds.
