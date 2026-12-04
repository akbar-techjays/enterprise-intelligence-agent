# Netflix Dispatch: system card

Repository `dispatch` · project `dispatch` · owner The Dispatch Team at Netflix (README sign-off; repository archived)
Commit `dd2837e82a0b` · generated 2026-12-04 by capture-system skill · status **draft**

> Every line says where it comes from: **code**, **doc**, **developer**, or **not recorded**. This card has 90 code-backed, 20 doc-backed, 0 developer and 15 not-recorded statements.

## What it does
Incident and signal management platform: it orchestrates existing tools (Slack, Google Workspace, Jira, PagerDuty and others) to create channels, documents, tickets and groups for each incident or case, assemble participants, send notifications and track tasks. A FastAPI backend with a Vue web UI, PostgreSQL storage and a plugin system for every integration. The README says the repository is archived and read-only from 1 September 2025. <sub>[doc: `README.md:30`, `README.md:32`, `README.md:3`, `pyproject.toml:8`]</sub>

**Used by**
- Netflix used it to manage security incidents; the README speaks of 'us' managing security incidents. <sub>[doc: `README.md:30`, `README.md:18`]</sub>
- Incident responders through Slack slash commands, shortcuts and interactive messages, and through the Vue web UI served from the same process. <sub>[code: `src/dispatch/plugins/dispatch_slack/incident/interactive.py:175`, `src/dispatch/main.py:265-266`]</sub>
- Detection systems that send security signals, either by POST /api/v1/{organization}/signals/instances or through an AWS SQS queue. <sub>[code: `src/dispatch/signal/views.py:70-72`, `src/dispatch/plugins/dispatch_aws/plugin.py:45-48`]</sub>

## Diagrams

### Architecture

```mermaid
flowchart LR
  ui["Vue 3 web UI<br/>static/dispatch"] -->|"/api/v1"| api["FastAPI api<br/>main.py + api.py"]
  slack["Slack"] -->|"/{org}/events/slack/*"| slackp["Slack plugin<br/>Bolt app"]
  slackp --> flows
  detect["Detection systems"] -->|"POST /signals/instances"| api
  sqs[("AWS SQS")] -->|"dispatch signals consume"| sigc["SQS signal consumer"]
  api -->|BackgroundTasks| flows["incident / case / signal flows"]
  proc["dispatch signals process"] --> flows
  sched["dispatch scheduler start<br/>schedule + ThreadPool"] --> flows
  api --> db[("PostgreSQL<br/>dispatch_core + dispatch_organization_slug schemas")]
  sigc --> db
  flows --> db
  flows --> plugins["Plugin instances per project<br/>conversation, ticket, storage, document,<br/>group, conference, oncall, email, AI"]
  plugins --> ext["Slack, Jira, Google Drive/Docs/Groups/Gmail/Calendar,<br/>PagerDuty, Opsgenie, Zoom, Teams, OpenAI"]
```
<sub>Drawn from `src/dispatch/main.py:268-269`, `src/dispatch/common/utils/cli.py:12-16`, `src/dispatch/incident/views.py:155-158`, `src/dispatch/cli.py:879-880`, `src/dispatch/cli.py:937-938`, `src/dispatch/scheduler.py:28-29`, `pyproject.toml:124-152`, `src/dispatch/plugins/dispatch_slack/incident/interactive.py:1193`</sub>

### Incident creation

```mermaid
sequenceDiagram
  participant U as Reporter (UI/Slack)
  participant API as FastAPI /incidents
  participant BG as Background task
  participant P as Project plugins
  participant DB as Postgres (org schema)
  U->>API: POST /{org}/incidents
  API->>DB: create incident
  API-->>U: 200 IncidentRead
  API->>BG: incident_create_flow(incident_id, org)
  BG->>P: ticket.create (Jira, falls back to internal ticket)
  BG->>P: participant-group.create (tactical, notifications)
  BG->>P: storage + document + conference + conversation
  BG->>P: add participants, welcome messages, canvas
  BG->>P: oncall.page(commander service) if priority.page_commander
  BG->>DB: commit
```
<sub>Drawn from `src/dispatch/incident/views.py:145-158`, `src/dispatch/incident/flows.py:179-267`, `src/dispatch/incident/flows.py:411-438`, `src/dispatch/plugins/dispatch_jira/plugin.py:351-360`</sub>

### Incident status

```mermaid
stateDiagram-v2
  [*] --> Active
  [*] --> Stable
  [*] --> Closed
  Active --> Stable: stable flow, review doc
  Active --> Closed: stable flow then closed flow
  Stable --> Closed: closed flow, archive channel, AI summary
  Stable --> Active
  Closed --> Active: un-archive, reactivate participants
  Closed --> Stable
```
<sub>Drawn from `src/dispatch/incident/enums.py:4-7`, `src/dispatch/incident/flows.py:724-758`</sub>

### Case status

```mermaid
stateDiagram-v2
  [*] --> New
  New --> Triage
  New --> Escalated
  New --> Stable
  New --> Closed
  Triage --> Escalated: creates incident
  Triage --> Stable
  Triage --> Closed
  Escalated --> Stable
  Escalated --> Closed
  Stable --> Closed
  Closed --> New
  Closed --> Triage
  Closed --> Escalated
  Closed --> Stable
```
<sub>Drawn from `src/dispatch/case/enums.py:4-9`, `src/dispatch/case/flows.py:742-880`</sub>

## Components

| Component | Responsibility |
|---|---|
| ASGI app and middleware (main.py) | Builds three FastAPI apps: the outer app (HSTS header, rate limiter), the API mounted at /api/v1, and the frontend that serves the built Vue bundle and falls back to index.html. API middleware opens a per-request SQLAlchemy session bound to the organization's schema, commits on success and rolls back on exceptions; Sentry, metrics and exception middleware wrap it. Plugins are installed and their event routes added at import time. <sub>[code: `src/dispatch/main.py:56-59`, `src/dispatch/main.py:76-83`, `src/dispatch/main.py:112-113`, `src/dispatch/main.py:255-262`, `src/dispatch/main.py:268-269`]</sub> |
| API routers (api.py) | One router per domain (incidents, cases, signals, plugins, users, tags, workflows, costs, data sources and more), mostly under /{organization}/... and behind the get_current_user dependency. <sub>[code: `src/dispatch/api.py:98-100`, `src/dispatch/api.py:175-177`, `src/dispatch/api.py:262-264`]</sub> |
| Domain packages (incident, case, signal, ...) | Code is grouped by subject: each package holds its models, views (routes), service (database access) and flows (orchestration across plugins). <sub>[doc: `docs/docs/administration/contributing/core.mdx:20`]</sub> |
| Incident flows (incident/flows.py) | Creates every external resource for an incident (ticket, tactical and notification groups, storage folder, incident document, conference, conversation, bookmarks, participant canvas), pages the commander, and runs the active, stable and closed status flows. <sub>[code: `src/dispatch/incident/flows.py:179-185`, `src/dispatch/incident/flows.py:724-730`]</sub> |
| Case flows (case/flows.py) | Creates case resources, pages the case type's oncall service when the priority asks for it, auto-closes cases whose type has auto_close, runs status transitions and escalates a case into an incident. <sub>[code: `src/dispatch/case/flows.py:281-290`, `src/dispatch/case/flows.py:726-733`, `src/dispatch/case/flows.py:1066-1076`]</sub> |
| Signals (signal/) | Stores incoming signal instances, extracts entities, applies snooze and deduplication filters, and creates a case when the signal definition has create_case set. <sub>[code: `src/dispatch/signal/flows.py:45-50`, `src/dispatch/signal/service.py:870`]</sub> |
| Plugin framework (plugins/base, plugin/) | Plugins are Python entry points in the dispatch.plugins group, registered in a process-wide PluginManager. Each project enables plugin instances, whose configuration is stored AES-encrypted in the database. Flows look up the single enabled instance of a type (conversation, ticket, storage, oncall, artificial-intelligence, ...) for the project. <sub>[code: `src/dispatch/common/utils/cli.py:19-27`, `src/dispatch/plugin/models.py:91-93`, `src/dispatch/plugin/service.py:52-63`]</sub> |
| Slack integration (plugins/dispatch_slack) | Largest plugin: a Slack Bolt app handling events, slash commands, actions and menus for incidents, cases and feedback, reached through /{organization}/events/slack/*; requests are matched to a plugin instance by verifying the Slack signing secret. A Socket Mode process is also available via `dispatch server slack`. <sub>[code: `src/dispatch/plugins/dispatch_slack/endpoints.py:52-62`, `src/dispatch/plugins/dispatch_slack/endpoints.py:79-82`, `src/dispatch/cli.py:1139-1144`]</sub> |
| AI service (ai/service.py) | Generates incident summaries from the post-incident review document, case signal summaries, tag recommendations, read-in summaries and tactical reports through the project's artificial-intelligence plugin. Prompts can be overridden per project in the database; prompts are truncated to the model's token limit with tiktoken. <sub>[code: `src/dispatch/ai/service.py:358`, `src/dispatch/ai/service.py:409-415`, `src/dispatch/ai/service.py:133-141`]</sub> |
| Authentication (auth/ and dispatch_core auth plugins) | get_current_user asks the configured authentication provider plugin for the user's email (basic JWT, PKCE/OIDC, trusted header, or AWS ALB) and creates the user on first sight. Roles per organization are Owner, Manager, Admin and Member; permission classes guard individual routes. <sub>[code: `src/dispatch/auth/service.py:256-275`, `src/dispatch/enums.py:52-56`, `src/dispatch/auth/permissions.py:109`]</sub> |
| Scheduler (scheduler.py and */scheduled.py) | A separate `dispatch scheduler start` process runs periodic jobs (reminders, cost calculation, syncs, reports) with the `schedule` library on a 100-thread pool; each job iterates over every organization schema and project. <sub>[code: `src/dispatch/scheduler.py:28-29`, `src/dispatch/cli.py:728-732`, `src/dispatch/decorators.py:34-46`]</sub> |
| Database and migrations (database/) | PostgreSQL through SQLAlchemy. Shared tables live in the dispatch_core schema; each organization gets its own schema dispatch_organization_<slug> with all tenant tables and full-text search, versioned by separate core and tenant Alembic revision trees. <sub>[code: `src/dispatch/database/manage.py:137-151`, `src/dispatch/organization/models.py:15`, `src/dispatch/config.py:220-227`]</sub> |
| Web UI (src/dispatch/static/dispatch) | Vue 3 single-page app with Vuetify, Vuex and Vue Router, built with Vite and served as static files by the backend. <sub>[code: `src/dispatch/static/dispatch/package.json:74`, `src/dispatch/static/dispatch/package.json:102`]</sub> |
| CLI (cli.py) | `dispatch` command: server start/develop/slack, scheduler, signals consume/process, database init/upgrade/restore, plugins and user management. <sub>[code: `pyproject.toml:121-122`, `src/dispatch/cli.py:870`, `src/dispatch/cli.py:873-875`]</sub> |

## How it works

### Reporting an incident (web UI or API)
1. POST /api/v1/{organization}/incidents stores the incident (creating the reporter as an individual if missing) and returns immediately. <sub>[code: `src/dispatch/incident/views.py:117-145`]</sub>
2. A FastAPI background task in the same web process then runs incident_create_flow (or the stable or closed variant, depending on the initial status). <sub>[code: `src/dispatch/incident/views.py:147-158`]</sub>
3. The background_task decorator opens a session on the organization's schema, because the request session is already closed. <sub>[code: `src/dispatch/decorators.py:101-113`]</sub>
4. incident_create_resources creates the ticket, tactical and notifications groups, storage folder, incident document, conference and conversation, each through the project's enabled plugin of that type, then sets the channel topic and bookmarks. <sub>[code: `src/dispatch/incident/flows.py:186-188`, `src/dispatch/incident/flows.py:208-215`, `src/dispatch/incident/flows.py:264-267`]</sub>
5. Reporter, commander, liaison and scribe are added to the tactical group and the channel and get welcome messages; suggested participants are added as observers; a participants canvas is created. <sub>[code: `src/dispatch/incident/flows.py:303-311`, `src/dispatch/incident/flows.py:347-356`]</sub>
6. Notifications go out and, if the incident priority has page_commander, the oncall plugin (PagerDuty or Opsgenie) pages the commander's service. <sub>[code: `src/dispatch/incident/flows.py:411-426`]</sub>

### Incident status changes
1. PUT /incidents/{id} saves the change and runs incident_update_flow in a background task, which dispatches on the previous and current status. <sub>[code: `src/dispatch/incident/views.py:205-214`, `src/dispatch/incident/flows.py:724-730`]</sub>
2. Moving to Stable sets stable_at, updates the incident document and creates the post-incident review document unless the incident type is excluded from review. <sub>[code: `src/dispatch/incident/flows.py:529-558`]</sub>
3. Moving to Closed deactivates participants, archives the channel, opens or makes read-only the documents if the storage plugin says so, closes linked cases, asks for feedback and asks the AI plugin for a summary. <sub>[code: `src/dispatch/incident/flows.py:563-574`, `src/dispatch/incident/flows.py:591-598`, `src/dispatch/incident/flows.py:612-613`]</sub>
4. Closing an active incident runs the stable flow first; reopening a closed incident un-archives the channel and reactivates participants. <sub>[code: `src/dispatch/incident/flows.py:753-756`, `src/dispatch/incident/flows.py:733-736`]</sub>

### Signal to case
1. A signal arrives either by POST /signals/instances (rate-limited to 1000/minute, matched to a signal definition by externalId or variant, else the default definition) or from the AWS SQS consumer, which long-polls the queue and deletes only messages it stored. <sub>[code: `src/dispatch/signal/views.py:70-72`, `src/dispatch/signal/views.py:86-102`, `src/dispatch/plugins/dispatch_aws/plugin.py:64-70`, `src/dispatch/plugins/dispatch_aws/plugin.py:154-155`]</sub>
2. The `dispatch signals process` loop picks up to 500 unprocessed instances per organization (no filter action, no case) in creation order and runs signal_instance_create_flow on each. <sub>[code: `src/dispatch/cli.py:990-1007`]</sub>
3. The flow extracts entities, then applies snooze and deduplication filters; a filtered instance stops there, as do canary signals and definitions without create_case. <sub>[code: `src/dispatch/signal/flows.py:63-70`, `src/dispatch/signal/flows.py:72-95`]</sub>
4. Without a custom deduplication rule, instances of the same signal within a 1-hour window are grouped together regardless of entities. <sub>[code: `src/dispatch/signal/service.py:874-878`, `src/dispatch/signal/service.py:810`]</sub>
5. Case type, priority, oncall service and conversation target are taken from the instance, then the signal definition, then the case type; the oncall service resolves the assignee. <sub>[code: `src/dispatch/signal/flows.py:97-128`]</sub>

### Case lifecycle and escalation
1. A new case gets a ticket and its participants resolved; group, storage folder and case document are only created when create_all_resources is set. <sub>[code: `src/dispatch/case/flows.py:294-311`, `src/dispatch/case/flows.py:1255-1291`]</sub>
2. If the case priority has page_assignee, the case type's oncall service is paged through the oncall plugin; a case type with auto_close closes the case immediately. <sub>[code: `src/dispatch/case/flows.py:319-338`, `src/dispatch/case/flows.py:365-367`]</sub>
3. Status moves through New, Triage, Escalated, Stable and Closed; a match statement on (previous, current) runs the right flows and silently ignores unexpected pairs. <sub>[code: `src/dispatch/case/enums.py:4-9`, `src/dispatch/case/flows.py:742-749`, `src/dispatch/case/flows.py:879-880`]</sub>
4. Escalating creates an active incident from the case (title, description and priority carried over), reuses the case channel if it has one, runs the incident create flow, copies the case timeline and adds case participants to the incident. <sub>[code: `src/dispatch/case/flows.py:1097-1106`, `src/dispatch/case/flows.py:967-979`, `src/dispatch/case/flows.py:986-987`]</sub>
5. Closing sets closed_at, archives a dedicated channel, updates the ticket and applies the storage plugin's open-on-close and read-only settings for open cases. <sub>[code: `src/dispatch/case/flows.py:649-683`]</sub>

### Slack interaction
1. Slack posts to /api/v1/{organization}/events/slack/event (or command, action, menu). Plugin event routers are mounted under /{organization}/events. <sub>[code: `src/dispatch/common/utils/cli.py:12-16`, `src/dispatch/plugins/dispatch_slack/endpoints.py:79-82`]</sub>
2. The handler loads every enabled slack-conversation instance in the organization and picks the one whose signing secret validates the request; otherwise it returns 403. <sub>[code: `src/dispatch/plugins/dispatch_slack/endpoints.py:40-49`, `src/dispatch/plugins/dispatch_slack/endpoints.py:73-76`]</sub>
3. Events and commands are acknowledged at once and handled by the Bolt app in a background task; actions and menus are handled synchronously. <sub>[code: `src/dispatch/plugins/dispatch_slack/endpoints.py:95-101`, `src/dispatch/plugins/dispatch_slack/endpoints.py:133-136`]</sub>

## Technology and why

| Technology | Used for | Why |
|---|---|---|
| Python 3.11, FastAPI 0.115, Pydantic 2 | Backend API, request models, CLI (click) and uvicorn server. <sub>[code: `pyproject.toml:17`, `pyproject.toml:48`, `pyproject.toml:68`]</sub> | _Not recorded._ Why FastAPI was chosen is not written down. |
| PostgreSQL with SQLAlchemy 2.0 and Alembic | All persistent state, one schema per organization, full-text search via TSVECTOR columns. <sub>[code: `src/dispatch/config.py:218`, `pyproject.toml:88`, `src/dispatch/incident/models.py:105-106`]</sub> | _Not recorded._ Why PostgreSQL and schema-per-tenant were chosen is not written down. |
| Vue 3, Vuetify 3, Vuex, Vite | The web UI in src/dispatch/static/dispatch. <sub>[code: `src/dispatch/static/dispatch/package.json:74`, `src/dispatch/static/dispatch/package.json:78`]</sub> | _Not recorded._ |
| schedule library with a thread pool | Periodic jobs in the scheduler process. <sub>[code: `src/dispatch/scheduler.py:16`, `src/dispatch/scheduler.py:41`]</sub> | _Not recorded._ Why an in-process scheduler instead of a job queue is not written down. |
| Slack Bolt (slack_bolt, slack_sdk) | Slack conversation plugin: events, commands, modals; HTTP or Socket Mode. <sub>[code: `src/dispatch/plugins/dispatch_slack/bolt.py:33`, `src/dispatch/cli.py:1193-1194`]</sub> | _Not recorded._ |
| OpenAI Python SDK 1.77 and tiktoken | The bundled artificial-intelligence plugin calls chat.completions; tiktoken counts and truncates prompts. <sub>[code: `pyproject.toml:62`, `src/dispatch/plugins/dispatch_openai/plugin.py:43`, `src/dispatch/ai/service.py:5`]</sub> | _Not recorded._ |
| spaCy (blank English model) | Phrase matching of terms in text. <sub>[code: `src/dispatch/nlp.py:8`, `src/dispatch/nlp.py:24-27`]</sub> | _Not recorded._ |
| MJML | Generating HTML emails; needs node on the path. <sub>[doc: `docs/docs/administration/settings/server.mdx:52`]</sub> | _Not recorded._ |
| Sentry, slowapi | Error reporting middleware on the API; IP-keyed rate limiting (used on signal ingest). <sub>[code: `src/dispatch/main.py:248`, `src/dispatch/rate_limiter.py:5`]</sub> | _Not recorded._ |
| Docker image python:3.11.13-slim-bullseye | Container image whose entry point is the dispatch CLI running `server start dispatch.main:app` on port 8000. <sub>[code: `Dockerfile:67`, `Dockerfile:138-139`]</sub> | _Not recorded._ |

## Key decisions

### Orchestrate existing tools instead of being a new tool
- **Problem:** Incident response involves many ad-hoc steps across tools people already use. <sub>[doc: `README.md:28`]</sub>
- **Chosen:** Every external action goes through a plugin type (conversation, ticket, storage, document, conference, oncall, ...), enabled per project. <sub>[code: `pyproject.toml:124-152`]</sub>
- **Why:** To leverage people's familiarity with existing tools such as Slack, GSuite and Jira. <sub>[doc: `README.md:30`]</sub>
- **Consequence:** Almost every flow step is a no-op with a log warning when the project has no enabled plugin of that type. <sub>[code: `src/dispatch/incident/flows.py:195-197`, `src/dispatch/incident/flows.py:427-428`]</sub>

### One PostgreSQL schema per organization
- **Problem:** _Not recorded._ The multi-tenancy requirement is not written down.
- **Chosen:** Each organization gets schema dispatch_organization_<slug>; requests and background jobs bind sessions with schema_translate_map. <sub>[code: `src/dispatch/main.py:124-142`, `src/dispatch/database/manage.py:137-142`]</sub>
- **Why:** _Not recorded._
- **Consequence:** Migrations come in two trees (core and tenant), and scheduled jobs loop over every organization schema and every project. <sub>[code: `src/dispatch/cli.py:447`, `src/dispatch/decorators.py:34-46`]</sub>

### In-process background work instead of a job queue
- **Problem:** _Not recorded._
- **Chosen:** Incident and case flows run as FastAPI BackgroundTasks inside the web process; periodic jobs run in a separate scheduler process using the schedule library. <sub>[code: `src/dispatch/incident/views.py:155-158`, `src/dispatch/scheduler.py:50-56`]</sub>
- **Why:** _Not recorded._
- **Consequence:** Derived from the code: there is no durable job record, so a flow interrupted by a web process restart is not retried automatically; POST /incidents/{id}/resources exists to re-run resource creation. <sub>[code: `src/dispatch/decorators.py:88-94`, `src/dispatch/incident/views.py:163-178`]</sub>

### Pluggable authentication providers
- **Problem:** Installations need either a quick start or integration with existing SSO. <sub>[doc: `docs/docs/administration/installation.mdx:85-87`]</sub>
- **Options considered:** Basic (username/password, JWT); PKCE / OIDC; Trusted HTTP header; AWS ALB
- **Chosen:** DISPATCH_AUTHENTICATION_PROVIDER_SLUG selects one auth provider plugin; the default is basic. <sub>[code: `src/dispatch/config.py:102-104`, `src/dispatch/auth/service.py:258-263`]</sub>
- **Why:** Basic is provided 'to get going quickly'; PKCE for more robust SSO. <sub>[doc: `docs/docs/administration/installation.mdx:85`]</sub>
- **Consequence:** Setting the slug empty disables authentication and every request runs as DISPATCH_AUTHENTICATION_DEFAULT_USER. <sub>[code: `src/dispatch/auth/service.py:261-263`]</sub>

### Lighter resources for signal-created cases
- **Problem:** Creating all external resources for every case is expensive when signals create many cases. <sub>[doc: `src/dispatch/case/flows.py:302-303`]</sub>
- **Chosen:** case_new_create_flow takes create_all_resources; when false, no group, storage folder or case document is created. <sub>[code: `src/dispatch/case/flows.py:288`, `src/dispatch/case/flows.py:1255`]</sub>
- **Why:** Stated in the code comment: cost when there are lots of signal cases. <sub>[doc: `src/dispatch/case/flows.py:303`]</sub>

### Encrypted secrets and plugin configuration
- **Problem:** Plugins need API tokens, which are plain text in env or .env by default. <sub>[doc: `docs/docs/administration/installation.mdx:79-81`]</sub>
- **Options considered:** plain text; kms-secret; metatron-secret
- **Chosen:** SECRET_PROVIDER can decrypt config values with AWS KMS or Netflix Metatron at start-up; plugin instance configuration is stored AES-encrypted with DISPATCH_ENCRYPTION_KEY. <sub>[code: `src/dispatch/config.py:33-34`, `src/dispatch/config.py:58-72`, `src/dispatch/plugin/models.py:91-93`]</sub>
- **Why:** _Not recorded._
- **Consequence:** Derived from the code: DISPATCH_ENCRYPTION_KEY has no default, so config loading fails without it, and changing it makes stored plugin configuration unreadable (the configuration property then logs a warning and returns None). <sub>[code: `src/dispatch/config.py:93`, `src/dispatch/plugin/models.py:135-146`]</sub>

## Configuration

| Setting | Value | Meaning |
|---|---|---|
| `DATABASE_HOSTNAME / DATABASE_CREDENTIALS / DATABASE_NAME / DATABASE_PORT` | `required / required / dispatch / 5432` | Postgres connection; credentials are 'user:password'. <sub>[code: `src/dispatch/config.py:204-210`]</sub> |
| `DATABASE_ENGINE_POOL_SIZE / MAX_OVERFLOW / POOL_RECYCLE / POOL_TIMEOUT` | `20 / 10 / 3600 / 30` | SQLAlchemy connection pool sizing. <sub>[code: `src/dispatch/config.py:211-217`]</sub> |
| `DISPATCH_ENCRYPTION_KEY` |  | Key for encrypting plugin instance configuration; required. <sub>[code: `src/dispatch/config.py:93`]</sub> |
| `DISPATCH_AUTHENTICATION_PROVIDER_SLUG` | `dispatch-auth-provider-basic` | Which auth provider plugin authenticates API calls; empty disables auth. <sub>[code: `src/dispatch/config.py:102-104`]</sub> |
| `DISPATCH_JWT_SECRET / DISPATCH_JWT_ALG / DISPATCH_JWT_EXP` | `none / HS256 / 86400` | Signing basic-auth JWTs; expiry in seconds. <sub>[code: `src/dispatch/config.py:131-133`]</sub> |
| `VITE_DISPATCH_AUTH_REGISTRATION_ENABLED` | `true` | When not 'false', POST /{organization}/auth/register is exposed (open self-registration). <sub>[code: `src/dispatch/config.py:96-99`, `src/dispatch/auth/views.py:443-445`]</sub> |
| `DISPATCH_AUTHENTICATION_PROVIDER_PKCE_JWKS, DISPATCH_JWT_AUDIENCE, DISPATCH_JWT_EMAIL_OVERRIDE` |  | PKCE/OIDC token validation settings. <sub>[code: `src/dispatch/config.py:143-145`]</sub> |
| `DISPATCH_AUTHENTICATION_PROVIDER_HEADER_NAME` | `remote-user` | Header trusted by the header auth provider. <sub>[code: `src/dispatch/config.py:155-157`]</sub> |
| `SECRET_PROVIDER` |  | kms-secret or metatron-secret to decrypt Secret-typed config values. <sub>[code: `src/dispatch/config.py:33`]</sub> |
| `DISPATCH_UI_URL` | `http://localhost:8080` | Base URL used in links back to the web UI. <sub>[code: `src/dispatch/config.py:92`]</sub> |
| `STATIC_DIR` | `<package>/static/dispatch/dist` | Built web UI to serve; empty serves no UI. <sub>[code: `src/dispatch/config.py:195-198`]</sub> |
| `METRIC_PROVIDERS, SENTRY_*` |  | Metric sinks and Sentry error reporting. <sub>[code: `src/dispatch/config.py:170-171`, `src/dispatch/config.py:201`]</sub> |
| `DISPATCH_MARKDOWN_IN_INCIDENT_DESC / DISPATCH_ESCAPE_HTML` | `False / None` | Markdown in incident descriptions; enabling it turns HTML escaping off unless set explicitly. <sub>[code: `src/dispatch/config.py:110-120`]</sub> |

## Limits and gotchas
- The project is archived: read-only from 1 September 2025, no issues or pull requests accepted. <sub>[doc: `README.md:3`]</sub>
- Derived from the code: `dispatch signals consume` calls each enabled signal-consumer instance's consume() one after another, and the AWS SQS consumer's consume() is an endless loop, so only the first project and plugin reached actually consumes; the others never start. <sub>[code: `src/dispatch/cli.py:911-926`, `src/dispatch/plugins/dispatch_aws/plugin.py:64`]</sub>
- Derived from the code: `dispatch signals process` reads the organization list once at start (new organizations need a restart) and loops with no sleep between passes. A separate main_processing_loop in signal/flows.py, which does refresh organizations and sleep, is not called anywhere in src. <sub>[code: `src/dispatch/cli.py:977-980`, `src/dispatch/signal/flows.py:423-428`]</sub>
- Derived from the code: SQS messages that fail parsing or validation are skipped without being deleted, so SQS redelivers them after the 40-second visibility timeout; Dispatch has no dead-letter handling of its own here. <sub>[code: `src/dispatch/plugins/dispatch_aws/plugin.py:87-89`, `src/dispatch/plugins/dispatch_aws/plugin.py:68`]</sub>
- Derived from the code: the AI service and the bundled OpenAI plugin do not match. The service reads configuration.chat_completion_model and calls chat_completion(prompt=..., system_message=...), but OpenAIConfiguration has only api_key, model and system_message, chat_completion takes only prompt, and the plugin reads self.api_key and self.model, which nothing sets. AI features likely need a different AI plugin (for example the netflix extra's internal plugins). <sub>[code: `src/dispatch/ai/service.py:420-426`, `src/dispatch/plugins/dispatch_openai/config.py:9-13`, `src/dispatch/plugins/dispatch_openai/plugin.py:39-40`, `pyproject.toml:117-118`]</sub>
- AI incident summaries are skipped for restricted or duplicate incidents, and when there is no review document, AI plugin or storage plugin; failures return a message string rather than raising. <sub>[code: `src/dispatch/ai/service.py:369-401`, `src/dispatch/ai/service.py:444-446`]</sub>
- Only one plugin instance of a type can be enabled per project unless the plugin allows multiple: enabling one disables the current one, and flows fetch exactly one with one_or_none(). <sub>[code: `src/dispatch/plugin/service.py:138-147`, `src/dispatch/plugin/service.py:60-62`]</sub>
- Plugin event routes (/{organization}/events/...) carry no Dispatch authentication; each plugin must authenticate its own requests, as Slack does with signing secrets. <sub>[code: `src/dispatch/common/utils/cli.py:11-16`, `src/dispatch/plugins/dispatch_slack/endpoints.py:40-49`]</sub>
- With the header auth provider, the reverse proxy must strip the header from client requests or authentication can be bypassed. <sub>[doc: `docs/docs/administration/settings/server.mdx:140-142`]</sub>
- Basic auth allows open self-registration by default, and any user the auth provider vouches for is created on first request with the Member role. <sub>[code: `src/dispatch/config.py:96-99`, `src/dispatch/auth/service.py:271-275`, `src/dispatch/auth/models.py:130`]</sub>
- A request for an organization slug with no schema returns HTTP 500 'Unknown database schema name', not 404. <sub>[code: `src/dispatch/main.py:129-135`]</sub>
- If Jira ticket creation fails, the plugin logs it and creates an internal fallback ticket of type jira-error-ticket; re-running resource creation retries the Jira ticket. <sub>[code: `src/dispatch/plugins/dispatch_jira/plugin.py:351-360`, `src/dispatch/incident/flows.py:187-188`]</sub>
- Case status transitions not listed in the match statement (for example Stable to Escalated) run no flows; transitions into Triage from other states only log a warning. <sub>[code: `src/dispatch/case/flows.py:766-769`, `src/dispatch/case/flows.py:879-880`]</sub>
- Scheduler periods are hard-coded and cannot be adjusted. <sub>[doc: `docs/docs/administration/cli.mdx:122`]</sub>
- The Slack Bolt app is one module-level object; for every incoming request its token, signing secret and configuration are overwritten with the matching plugin instance's values. <sub>[code: `src/dispatch/plugins/dispatch_slack/bolt.py:33`, `src/dispatch/plugins/dispatch_slack/endpoints.py:63-69`]</sub>
- Model context limits are a small hard-coded table (gpt-4o and two Claude 3.x names); any other model is assumed to have 128,000 tokens, minus a 5% buffer. <sub>[code: `src/dispatch/ai/service.py:64-78`]</sub>

## Where the docs and the code disagree

The code is what runs today. Fix the doc or the code, then update this card.

### How often incident cost is calculated
- **Docs say:** Incident response cost is calculated for all incidents every 5 minutes. <sub>[doc: `docs/docs/administration/settings/incident/incident-cost-type.mdx:3`, `docs/docs/administration/settings/server.mdx:190`]</sub>
- **Code says:** The job runs every hour (and the case cost job too). <sub>[code: `src/dispatch/incident_cost/scheduled.py:22`, `src/dispatch/case_cost/scheduled.py:22`]</sub>
- **Impact:** Cost figures on open incidents can be up to an hour old, not five minutes.

### Default authentication provider
- **Docs say:** The server settings page says Dispatch ships by default with a PKCE authentication provider. <sub>[doc: `docs/docs/administration/settings/server.mdx:62`]</sub>
- **Code says:** The default slug is dispatch-auth-provider-basic (username/password with open registration). <sub>[code: `src/dispatch/config.py:102-104`]</sub>
- **Impact:** An operator who trusts the doc may expose a basic-auth instance with open self-registration.

### `dispatch signals consume` concurrency
- **Docs say:** The command's docstring says it sets up consumer threads for all active signal-consumer plugins and restarts them if they die. <sub>[doc: `src/dispatch/cli.py:884-886`]</sub>
- **Code says:** The body calls each plugin's consume() in turn in the main thread, with no threads and no restart. <sub>[code: `src/dispatch/cli.py:923-930`]</sub>
- **Impact:** With more than one project or consumer, only the first one consumes signals (the SQS consume() never returns).

### Database CLI commands
- **Docs say:** The CLI docs list `dispatch database populate` and `sync-triggers`. <sub>[doc: `docs/docs/administration/cli.mdx:172`, `docs/docs/administration/cli.mdx:174`]</sub>
- **Code says:** Derived from the code: the database group defines init, restore, dump, drop, upgrade, merge, heads, history, downgrade, stamp and revision, but no populate or sync-triggers. <sub>[code: `src/dispatch/cli.py:263-264`, `src/dispatch/cli.py:607`]</sub>
- **Impact:** Following the docs fails with 'No such command'.

### Database restore file location
- **Docs say:** The .dump file must be in the current directory and named dispatch-backup.dump. <sub>[doc: `docs/docs/administration/cli.mdx:212`]</sub>
- **Code says:** restore takes --dump-file, with dispatch-backup.dump only as the default. <sub>[code: `src/dispatch/cli.py:326-331`]</sub>
- **Impact:** Minor: any path can be restored.

### MJML_PATH default
- **Docs say:** Default is /node_modules/.bin. <sub>[doc: `docs/docs/administration/settings/server.mdx:50`]</sub>
- **Code says:** Default is the package's static/dispatch/node_modules/.bin. <sub>[code: `src/dispatch/config.py:106-109`]</sub>
- **Impact:** Email rendering fails if MJML is installed where the doc says but MJML_PATH is left unset.

## Reusable pieces

| Piece | Unit | How to reuse | Where |
|---|---|---|---|
| Create incident API | endpoint | call_endpoint: `POST /api/v1/{organization}/incidents with an IncidentCreate body and a bearer token` | `src/dispatch/incident/views.py:117-118` |
| Ingest signal instance API | endpoint | call_endpoint: `POST /api/v1/{organization}/signals/instances with raw signal JSON (externalId or variant selects the definition)` | `src/dispatch/signal/views.py:70-72` |
| Create case API | endpoint | call_endpoint: `POST /api/v1/{organization}/cases` | `src/dispatch/case/views.py:162-163` |
| Plugin base classes | module | import: `subclass dispatch.plugins.bases.TicketPlugin (or another type) and register under the dispatch.plugins entry point` | `src/dispatch/plugins/bases/artificial_intelligence.py:12-13` |
| Prompt token truncation | module | copy: `prepare_prompt_for_model(prompt, model_name)` | `src/dispatch/ai/service.py:133-141` |
| Scheduler with thread pool | module | copy: `@scheduler.add(every(1).hour, name="job")` | `src/dispatch/scheduler.py:22-62` |

## Open questions for the team
- [ ] Who owns or maintains this code now that the upstream repository is archived (any active fork)?
- [ ] Which services or teams call the Dispatch API or send signals to it, beyond Slack users and the SQS consumer?
- [ ] Why one PostgreSQL schema per organization rather than a tenant column or separate databases?
- [ ] Why in-process FastAPI BackgroundTasks and the `schedule` library rather than a durable job queue? How are interrupted incident flows detected and recovered in production?
- [ ] Is the bundled OpenAI plugin expected to work with ai/service.py, or did Netflix use an internal AI plugin (dispatch-internal-plugins)? Which model was used?
- [ ] Is `dispatch signals consume` meant to run once per project (one process each), given that the SQS consumer never returns?
- [ ] Is `dispatch signals process` (no sleep, organizations loaded once) the intended production loop, or main_processing_loop in signal/flows.py?
- [ ] Which deployment layout was used in production (web, scheduler, signal consume/process, Slack socket mode processes; how many replicas)?
