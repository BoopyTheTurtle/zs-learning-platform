# Registering a platform with the LTI 1.3 tool

Core runs as an LTI 1.3 tool (spec #216, ticket #257). A learning platform, ILIAS for example, launches it. This page tells an operator what to set. The plan is `ilias-backbone-plan.md`; the routes are in `contracts/core.openapi.yaml` under `/v1/lti`.

The tool is off until a registration exists. With none, every `/v1/lti` route answers 404 `lti_disabled`.

## Settings of core

| Variable | Meaning |
|---|---|
| `CORE_LTI_REGISTRATIONS` | A JSON list of registrations, as text |
| `CORE_LTI_REGISTRATIONS_FILE` | Path of a JSON file with a list of registrations; core adds it to the variable's list |
| `CORE_LTI_TOOL_URL` | Where browsers reach core from outside, for example `https://learn.example.org/api/core` |
| `CORE_LTI_WEB_URL` | Where browsers reach the web app, for example `https://learn.example.org` |
| `CORE_LTI_PRIVATE_KEY_FILE` | Path of our RSA signing key, a PEM file |
| `CORE_LTI_PRIVATE_KEY` | The same key as PEM text, for a secret store that gives variables only |
| `CORE_LTI_RETIRED_PUBLIC_KEYS_FILE` | A PEM file of public keys we stopped signing with; they stay in our key set |
| `CORE_LTI_WORKER_INTERVAL_S` | Seconds between two passes of the worker that sends scores to the platform and syncs rosters. Default 60; 0 turns the loop off |
| `CORE_LTI_GRADE_MAX_TRIES` | Tries before a score post is `failed`. Default 6 |
| `CORE_LTI_ROSTER_INTERVAL_S` | Seconds after which the worker reads a course's roster again. Default 900; 0 leaves the sync to an instructor's launch |

Core refuses to start when a registration exists and a URL is missing, when two registrations share an `id` or share `issuer` and `client_id`, or when `CORE_ENV` is not `dev` and no signing key is set.

## One registration

```json
[
  {
    "id": "ilias-main",
    "issuer": "https://ilias.example.org",
    "client_id": "<the client ID the platform gave the tool>",
    "deployment_ids": ["<deployment ID>"],
    "auth_login_url": "https://ilias.example.org/<authorization endpoint>",
    "key_set_url": "https://ilias.example.org/<key set endpoint>",
    "token_url": "https://ilias.example.org/<access token endpoint>",
    "roles": {
      "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner": "learner",
      "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor": "instructor"
    },
    "presentation": "frame"
  }
]
```

- `id` is our own short name, in lower-case letters, digits, `-`, and `_`. Users, groups, and audit entries carry it. Keep it for the life of the registration.
- `roles` maps an LTI role URI to `learner`, `instructor`, `content_owner`, or `admin`. A role outside the table maps to nothing, and a launch with no mapped role is refused (`lti_no_role`). Without `roles`, the table holds the two lines above. No line can map to `medical_reviewer`.
- `presentation` is `frame` (default) or `new_tab`.
- `token_url` is where core asks for an access token before it calls the platform's grade service. Without it no score returns.
- `service_hosts` lists further hosts of the platform's services, each as `host` or `host:port`, for a platform whose grade service sits on another host than the URLs above. See "Which addresses core calls".
- `keys` may replace `key_set_url`: a list of the platform's public keys as JWKs. Core then makes no call to the platform to verify a launch.
- Every URL must be reachable inside the deployment's own networks (closed mode, ADR-0009). Core fetches `key_set_url` and caches the answer for five minutes.

## What the platform needs from us

| Field at the platform | Value |
|---|---|
| Login initiation URL | `<CORE_LTI_TOOL_URL>/v1/lti/login` |
| Redirect or launch URL | `<CORE_LTI_TOOL_URL>/v1/lti/launch` |
| Public key set URL | `<CORE_LTI_TOOL_URL>/v1/lti/jwks` |
| Deep linking (content selection) URL | `<CORE_LTI_TOOL_URL>/v1/lti/launch` |

A link names its page with the custom parameters `target`, `course_id`, and `module_id` (contract schema `LtiTarget`), for example `target=module` and `module_id=<UUID>`.

## An instructor picks content (deep linking)

A platform that supports Deep Linking 2.0 lets an instructor add our content without typing an ID. The instructor chooses "add content" in the platform's course, and the platform launches the tool with a deep-linking request. The web app shows the picker: the published courses, their modules, the module tests, the final test, and the tools. The instructor chooses, and the app returns a signed answer to the platform, which stores one link per choice.

Only an instructor or a content owner answers a deep-linking request. A request is answered once, within one hour. Each answer writes `lti.deep_link` to the audit log with the targets linked. A link to a module test or a final test asks the platform for a gradebook column with a maximum of 100.

Where the platform lacks deep linking, the instructor adds a link by hand with the custom parameters above.

## Who sees a linked course

A learner sees a course only when the course is assigned to the learner's group. The platform's course is the group, so core assigns on launch:

- When an instructor launches a link that names a course, a module, a module test, or a final test, core assigns that course to the group of the platform's course. It writes `course.assign_group` with `via: lti` to the audit log.
- A learner's launch assigns nothing. A learner who opens a link before any instructor did gets "not found".

So after adding a link, the instructor opens it once. From then on every member of the platform's course sees the course. An instructor removes the assignment on the course's administration page.

## A test result returns to the gradebook (grade return)

A platform that supports Assignment and Grade Services 2.0 names a gradebook column (a line item) in the launch of a link. Core keeps it for each link that opens a module test or a final test. When a learner who came from the platform submits such a test, core posts the result to that column: the platform's own subject ID of the learner, the percent as a score out of 100, and the time. While a written answer awaits an instructor's grade, the post says `Pending` and carries no score. When the instructor grades or overrides, core posts the final score. Practice posts nothing. The post states a result; it certifies no competence.

No name, no answer text, and no ID of ours leaves core in a post.

A test that two links of one platform course open posts to both columns. A learner who signed in on our own page posts nothing.

Core never calls the platform while a learner submits. It writes the score to an outbox, and a worker inside core sends it:

- The worker runs every `CORE_LTI_WORKER_INTERVAL_S` seconds. It starts with core when a registration exists and the interval is above 0.
- A failed post waits 1 minute, then 5 minutes, 15 minutes, 1 hour, and 4 hours. After `CORE_LTI_GRADE_MAX_TRIES` tries it is `failed` and core stops trying.
- The instructor sees pending and failed posts on the group dashboard, under "Vērtējumi mācību platformā". The route is `GET /v1/groups/{group_id}/lti/grade-posts`.
- Each sent score writes `lti.score` to the audit log.

To send the due scores by hand, for example after the platform came back, run one pass in the core container:

```bash
uv run --no-dev python -m app.lti_worker          # every kind of work, once
uv run --no-dev python -m app.lti_worker grades   # only the scores
```

The command prints the counts, for example `{"grades": {"sent": 3, "retry": 0, "failed": 0}}`. A `failed` post is not tried again; the next score of that attempt starts a new post.

The codes of a failed try: `platform_unreachable` (no answer, or a server error), `token_refused` (the token endpoint or the grade service refused our credentials: check `client_id`, `token_url`, and that the platform holds our key set URL), `line_item_missing` (the platform has no such column, or its address is outside the registration's hosts), `score_refused` (the platform refused the score itself).

## The platform's course members are the group (roster sync)

A platform that supports Names and Role Provisioning Services 2.0 names the roster service of its course in each launch. Core keeps that address with the course's group and reads the roster from it:

- After an instructor's launch, at the worker's next pass.
- Again whenever the last try is `CORE_LTI_ROSTER_INTERVAL_S` seconds old.

A sync makes the group match the roster. An active member with a learner or instructor role joins with that role. A member who never launched gets a pseudonymous user, so the instructor's dashboard shows the whole course at once. A member the platform no longer lists, or lists as inactive, leaves the group; so does a member whose role maps to neither course role. A changed role in the platform changes the role in the group. Scope follows at once: an instructor sees the learners of the synced group and no others, and a removed instructor loses the group's dashboard, learners, and review queue.

Every user whose membership changed gets a new access stamp, so a token that still names the old groups is refused with `token_stale` and the web app fetches a fresh one.

A sync reads three fields of a member: the subject, the roles, and the status. It drops names, e-mail addresses, and pictures, as a launch does. It never sets a clearance and never changes the roles a launch gave a known user; only a launch or our administrator changes those. A user our administrator deactivated stays out of the group.

A sync that cannot read the whole roster changes nothing and tries again after the interval. Each sync writes `group.sync` to the audit log: the counts, and the pseudonymous IDs of the members added, removed, and changed. To sync every course now, run in the core container:

```bash
uv run --no-dev python -m app.lti_worker rosters --every
```

## Which addresses core calls

Core starts calls to a platform for four things only: the key set (`key_set_url`), an access token (`token_url`), and the grade service and the roster service whose addresses a launch names. A launch is signed, but its content comes from the platform, so core checks every service address before it keeps or calls it:

- The address must be `http` or `https` and sit on a host of the registration: the host of `issuer`, `auth_login_url`, `key_set_url`, or `token_url`, or a host listed in `service_hosts`. Host and port must both match.
- A launch that names a grade or roster service on any other host still opens its page, but core keeps no address for it and writes `lti.service_refused` to the audit log.
- Core checks again before each call, checks the address of a line item and of a roster's next page the platform returns, and follows no redirect.

So a forged or mistaken launch cannot point core at another address, inside or outside the deployment. In closed mode the platform sits on the internal network and core has no route out (ADR-0009).

## The web app in launched mode

A launch ends at `<CORE_LTI_WEB_URL>/lti/launched`. The web app trades the launch's single-use code for a session and opens the target page. In that tab it shows no sign-in page, no navigation, and no language switch of its own, and it uses the language of the launch. One build serves both modes: a tab that no platform launched is the standalone app.

The web image refuses every frame by default. A deployment that a platform shows in a frame sets `FRAME_ANCESTORS` on the `web` service to that platform's origin, for example `FRAME_ANCESTORS=https://ilias.example.org`. The value becomes the `frame-ancestors` directive of the `Content-Security-Policy` header.

With `presentation: new_tab` the platform should open the link in a new window. When it shows the app in a frame all the same, the app offers a button that opens it in a new tab.

## A demo without a platform

A `dev` deployment can play the platform itself. Set `CORE_LTI_DEV_PLATFORM=1` in `.env` and start the stack with the dev overlay. Open `http://localhost:5173/api/core/v1/dev/lti-platform/course`: the page lists a launch link for each published course, module, and tool, as a learner, an instructor, or a content owner. Each link runs a real launch against core. For the framed view, also set `FRAME_ANCESTORS='self'`.

A launched learner sees a course only when the course is assigned to the launch's group. Open a link of the course once as an instructor: that launch assigns the course to the group "Demo kurss (platforma)".

The link "Pievienot saturu" on that page plays deep linking: it sends an instructor to the picker, and the stand-in shows the links a platform would store. It stores none itself.

The stand-in also keeps a gradebook. Launch a module test as a learner and submit it; within a minute the course page lists the score under "Vērtējumu žurnāls". Core's worker posts the score to core's own stand-in at `CORE_LTI_DEV_PLATFORM_INTERNAL_URL` (default `http://127.0.0.1:8001`, core's own port). The gradebook lives in memory and empties at a restart.

Core refuses `CORE_LTI_DEV_PLATFORM` when `CORE_ENV` is not `dev`.

## The signing key

The key signs what the tool sends to a platform: deep-linking responses, and the request for an access token before grade return and roster sync. It is a deployment secret and never enters git.

1. Generate it on the deployment host: `openssl genrsa -out lti-tool-key.pem 2048`.
2. Give core the file through a secret mount and set `CORE_LTI_PRIVATE_KEY_FILE` to its path. Only core's user may read it.
3. To rotate, export the old public key (`openssl rsa -in old.pem -pubout`), add it to the file named by `CORE_LTI_RETIRED_PUBLIC_KEYS_FILE`, and switch `CORE_LTI_PRIVATE_KEY_FILE` to the new key. Remove the old public key once nothing signed with it can still be valid.

In `dev`, core generates a key at start when none is set. That key changes at each restart.

## What a launch does

A launch creates a pseudonymous user on first sight of the platform's issuer and subject, and finds it afterwards. Core stores no name and no e-mail address (ADR-0012). The session's roles follow the role table. Clearance starts at `public` and only our administrator changes it. The platform's course maps to one group; the launched user joins it as learner or instructor.

Each launch writes `lti.launch` to the audit log. Each refusal writes `lti.launch_refused` with its code.
