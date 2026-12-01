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

## The web app in launched mode

A launch ends at `<CORE_LTI_WEB_URL>/lti/launched`. The web app trades the launch's single-use code for a session and opens the target page. In that tab it shows no sign-in page, no navigation, and no language switch of its own, and it uses the language of the launch. One build serves both modes: a tab that no platform launched is the standalone app.

The web image refuses every frame by default. A deployment that a platform shows in a frame sets `FRAME_ANCESTORS` on the `web` service to that platform's origin, for example `FRAME_ANCESTORS=https://ilias.example.org`. The value becomes the `frame-ancestors` directive of the `Content-Security-Policy` header.

With `presentation: new_tab` the platform should open the link in a new window. When it shows the app in a frame all the same, the app offers a button that opens it in a new tab.

## A demo without a platform

A `dev` deployment can play the platform itself. Set `CORE_LTI_DEV_PLATFORM=1` in `.env` and start the stack with the dev overlay. Open `http://localhost:5173/api/core/v1/dev/lti-platform/course`: the page lists a launch link for each published course, module, and tool, as a learner, an instructor, or a content owner. Each link runs a real launch against core. For the framed view, also set `FRAME_ANCESTORS='self'`.

A launched learner sees a course only when the course is assigned to the launch's group. Open a link of the course once as an instructor: that launch assigns the course to the group "Demo kurss (platforma)".

The link "Pievienot saturu" on that page plays deep linking: it sends an instructor to the picker, and the stand-in shows the links a platform would store. It stores none itself.

Core refuses `CORE_LTI_DEV_PLATFORM` when `CORE_ENV` is not `dev`.

## The signing key

The key signs what the tool sends to a platform (deep-linking responses, grade return, roster sync). It is a deployment secret and never enters git.

1. Generate it on the deployment host: `openssl genrsa -out lti-tool-key.pem 2048`.
2. Give core the file through a secret mount and set `CORE_LTI_PRIVATE_KEY_FILE` to its path. Only core's user may read it.
3. To rotate, export the old public key (`openssl rsa -in old.pem -pubout`), add it to the file named by `CORE_LTI_RETIRED_PUBLIC_KEYS_FILE`, and switch `CORE_LTI_PRIVATE_KEY_FILE` to the new key. Remove the old public key once nothing signed with it can still be valid.

In `dev`, core generates a key at start when none is set. That key changes at each restart.

## What a launch does

A launch creates a pseudonymous user on first sight of the platform's issuer and subject, and finds it afterwards. Core stores no name and no e-mail address (ADR-0012). The session's roles follow the role table. Clearance starts at `public` and only our administrator changes it. The platform's course maps to one group; the launched user joins it as learner or instructor.

Each launch writes `lti.launch` to the audit log. Each refusal writes `lti.launch_refused` with its code.
