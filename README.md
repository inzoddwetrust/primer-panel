# primer-panel

The Panel of Primer, on the form of the product template `primer-blank`:
FastAPI, SQLAlchemy (async), Postgres, Redis, alembic and Vue 3. The deploy
machine `pridem` installs it from `primer.yaml`.

- `primer.yaml` -- what the machine installs: the stack `primer-panel`,
  edition `core`, the sources of its environment, routes for the frontend and
  the API. It declares no `test`: the Panel's unit tests run in its CI (the
  owner's decision of 22.11). comms is its dependency (DM-160): `>=4.3,<5`,
  in the edition, the options `telegram`, `login` and `oauth` all required
  (DM-249: `oauth` -- comms' door of the AI clients, on the domain `auth`,
  routed to `comms-auth`), the seams `COMMS_API_URL` and
  `COMMS_SERVICE_TOKEN` from comms (`app/seams.py`); the Panel provides
  comms `OAUTH_ISSUER` (the root of the domain `auth`) and
  `OAUTH_RESOURCE_URL` (`/mcp` on the domain `api`).
- `primer.lock` -- the exact comms: `v4.6.2` at its commit (DM-249: comms'
  base on the Panel's server stands at `0049`, comms v4.5.0's head and
  v4.6.0's base; the upgrade needs no step by hand; DM-398: v4.6.2 -- "Allow"
  pressed twice keeps the connection -- has no migration of its own).
- `comms-profile/` -- the Panel's profile for comms (data of the machine):
  comms' chat baseline, three `msg.*` types each with a category; the door's
  rights `read` and `act` and its one role `person` (`oauth`), the texts of
  the door's pages in English and Russian (`templates/`); CI runs `comms
  validate --profile` with the comms of `primer.lock`.
- `deploy/panel-passport.example.yaml` -- the sample of the passport of the
  Panel's own box, without one value: the file of the Panel's first install
  on a bare box (`pridem install --passport <file>`); each `<...>` names where
  its value comes from. Changed by DM-317 (R-25 cancelled): once the Panel
  runs, its box is connected to it as a server that runs already, and its
  passport lives in the Panel, as every server's.
- `docker-compose.storage.yml` -- the second entry, `panel-storage` (DM-203):
  the Panel's object storage, RustFS pinned by digest, `persistent: true`,
  its root secret minted. No port, no route: its point `files` is for the
  services that take `PRODUCT_STORAGE_ADDRESS` (comms from v4.3.0 asks it
  only with its option `llm`, which the Panel keeps off), the value `panel-storage-panel-storage:9000`. No code of
  the Panel uses it yet.
- `backend/` -- the API. `app/main.py` is the factory
  (`uvicorn --factory app.main:create_app`): it builds the application's state
  -- settings, the database engine and its sessions, the Redis client -- and
  hands it to requests through FastAPI dependencies (`app/core/state.py`);
  nothing is created at import time, and `tests/singletons.py` fences it.
  `app/core/` holds the database sessions, Redis, the one form of errors
  (`{"error": {"class", "message"}}`), the client's address and rate limits:
  a minute's count per source (an IPv6 address by its `/64`) on the public
  routes -- `/auth/telegram/start` and `/auth/telegram/return` 20 each,
  answered by the sign-in's `#reason=try_later`; `/agent/v1/register` and
  `/api/v1/invites/accept` 10 each, 429 with `Retry-After` (DM-212). A log
  line keeps no value of `invite`, `code` or `state` of a URL's query.
  `primer_report/` serves `/health` (its checks: `db`, `schema`, `redis`; its
  seams -- `app/seams.py`, held equal to `primer.yaml` by a test) and
  `/ready` and writes JSON logs (TZ section 11).
- People and access (PRIMER-PANEL-TZ-1 sections 2, 3, 5): `app/projects/`
  (projects of two kinds, servers), `app/access/` (people, memberships with
  their permissions -- the closed list `Permission` -- invites, Panel grants,
  the rules of giving and taking, the API under `/api/v1`), `app/audit/`
  (append only). The superadmin is the person whose Telegram id the Panel's
  passport names: `SUPERADMIN_TELEGRAM_ID`, a `param` of `primer.yaml`. The
  API's own description (`/docs`, `/redoc`, `/openapi.json`) is not served.
- A server's passport (DM-158; changed by DM-246, DM-310):
  `/servers/:serverId/passport`, from the server's card -- its fields, the
  rules of those that are not obvious, its secrets with their values (DM-310).
  The passport and its secrets are kept in the Panel's own base
  (`app/passports/`): the secrets sealed by a key derived from the Panel's age
  key (`OPS_AGE_KEY`, the file `/run/panel/ops-age.key`); the box's `sops`
  file and the copy in `primer-ops` are made from the base in the background.
  `GET /api/v1/servers/{id}/passport` reads it from the base; `PUT
  .../passport/field` and `.../passport/secret` (the permission `passport`)
  are one version up each, checked by the pinned machine's loader; a stale
  `base` is refused 409, no merge. `POST .../passport/apply` queues `update`;
  it is applied when the newest green verified verdict whose `fetch_passport`
  took the passport from the Panel (`source: panel`) names its version or a
  later one.
- A new server (DM-157; changed by DM-241): `/projects/:projectId/servers/new`
  -- its passport first: checked by the pinned machine's loader, kept in the
  base, the server waiting for its box; then one command, shown once: the
  machine's `install.sh` with the server's one-time token (an hour, the
  permission `servers`) in the environment, never an argument, and the
  Panel's address; the box registers, and the Panel queues `install`.
- A server that runs already (DM-317) -- the Panel's own among them: on the
  same page, a token of the project and one command, shown once. Its first
  half sends the passport the box runs on (the machine's copy,
  `/opt/pridem/passport.yaml`, the token in a header read from stdin) to
  `POST /api/v1/connect/passport`, which makes the server of it (`came_running`)
  at its own version; its second half is `install.sh` with the same token.
  No `install` is queued for such a server: its product runs, and the next
  `update` is its "↑".
- A run waiting for a key to a repository (DM-159): on the run's page and the
  server's card, the public key (no secret: every member of the project sees
  it), the page of the repository's deploy keys when the machine named one,
  the rights it needs, until when -- read from the run's own lines: the last
  `notice` `key_needed` opens the wait, the first `step_finished` after it
  closes it (`ok` -- granted), `run_finished` ends it (`app/runs/keys.py`).
  The box goes on by itself; the Panel sends it nothing. The page gets
  `key_wait`, the stream `event: key`, the card `GET
  /api/v1/servers/{id}/key-wait`.
- A run (DM-156): `/servers/:serverId/runs/:runId` -- its ladder of steps
  live, its log, its verdict, "repeat" and "copy for an LLM" (the report the
  box sent in the envelope, byte for byte). The lines come as server-sent
  events from `GET /api/v1/streams/servers/{id}/runs/{run_id}` -- `id` is the
  line's `seq`, `Last-Event-ID` goes on, a gap waits for its line; the path
  `/api/v1/streams/` has `buffering: false` and `read_timeout: 120s` on the
  route. The state of a run -- running, finished, abandoned, a silent box --
  is the box's fields (`app/runs/status.py`).
- A server's card (DM-155): `/servers/:serverId` -- its head (the fleet's
  row), what stands on it as the box measured it, its runs, and the verbs of
  the machine's registry that end with a verdict as buttons (`GET
  /api/v1/servers/{id}/verbs`; DM-202: not `check`, `register`, `ssl status`,
  `db connect` -- and what is not a button is not queued either), only with
  the permission for the server's role. Changed by DM-229: the page makes
  tasks of them (`frontend/src/actions.ts`) by the server's role and state,
  each through a window that is its confirmation; a destructive one waits
  for the tick "I understand", and the Panel puts the server's name the API
  checks (`app/agent/verbs.py`); start, stop and restart are at each stack's
  entry and container. Right after a button the command's screen waits for
  the server (`GET /api/v1/servers/{id}/commands/{command_id}`), then the run's.
  A run's outcome is said by the facts of its verdict's steps (`findings`).
- The auto-update of a test server (DM-325, `app/agent/autoupdate.py`): a
  token per server, in the open on its page, with its branch and a daily
  time (UTC kept, the person's clock shown). `POST /hook/update` with
  `Authorization: Bearer <token>` -- outside `/api/v1`, no cookie, no Origin
  -- writes the branch into the passport when it differs and queues `update`
  of the server on behalf of the token's maker; `GET /hook/update` answers
  `{state, reason, commit, run_url}` of the last one. A server of another
  role, or one with an update or a run going, is `409` with that answer and
  its reason; the worker queues the same once a day.
- The fleet (DM-154): `/`, the servers of the projects a person sees, red
  first, read again every 30 s; `GET /api/v1/servers` gives each with the
  facts its box sent (`null` -- no data) and the reasons it is red
  (`app/fleet/reasons.py`: no heartbeat for 90 s, a verdict not verified, a
  red verdict, a service unhealthy, the machine behind the Panel's pinned
  release, the certificate due by the machine's own moment), in the fleet's
  order. The person's page moved to `/me`.
- The screens of access (DM-152): `/projects` (the projects a person sees;
  the superadmin makes them), `/projects/:projectId` (people and their
  permissions, the admin the superadmin appoints, invites -- a link shown
  once) and `/superadmin/admins` (every admin × every permission). The
  columns are the API's list, `GET /api/v1/permissions`; a member's row shows
  `effective` (an admin's `people` is the API's) and a change sets
  `permissions`, keeping what the giver cannot see. The page shows only what
  a person may do; the API checks every action again.
- The agent's side (DM-153): `app/agent/` -- `/agent/v1/` by contract 4 of
  the deploy machine (`pridem.protocol`, the wheel of its release in
  `requirements.lock`): a box registers by a one-time token of its project
  and signs every request with its ed25519 key, of which the Panel keeps the
  public half; heartbeat, the queue of commands (a long-poll; giving is
  taking; one taken command per server), the events of a run by `(run_id,
  seq)`, its verdict in a signed envelope, history. People put commands in a
  server's queue under `/api/v1/servers/{id}/commands`, each checked against
  the machine's verbs and the person's permission.
- Sign-in (DM-150): comms' sign-in module vouches for who came (Telegram);
  the Panel keeps the binding of the attempt to the browser (the cookie
  `panel_login` against the `state` of the return), decides by the Telegram
  id -- the superadmin, an invite, a member, else refused with the id shown
  -- and keeps the session: `panel_session`, an opaque token whose sha256
  lives in Redis for seven days. Revoking access, deactivating and a new
  superadmin close every session of the person at once (an epoch per person).
  `GET /auth/telegram/start`, `GET /auth/telegram/return`, `POST
  /auth/logout`; every end of sign-in is a redirect to the frontend.
  `COMMS_API_URL` and `COMMS_SERVICE_TOKEN` are seams of comms (DM-160);
  `DOMAIN_FRONTEND`, `DOMAIN_API` and `DOMAIN_AUTH` come from the passport.
- MCP (DM-249): `https://<api>/mcp`, the SDK `mcp`, stateless Streamable
  HTTP. An AI assistant (Claude, ChatGPT) signs the person in through comms'
  door on the domain `auth` and brings comms' token (ES256, its keys at
  comms' `/api/v1/oauth/keys`); `app/mcp/token.py` checks it -- any refusal
  one 401, its reason in the log; no keys of comms -- 503 with
  `Retry-After`. Only a person with the grant `mcp` (the superadmin gives
  it; the superadmin holds it always) connects: `app/mcp/book.py` keeps
  comms' address book of them (after each grant, at start and every ten
  minutes). The tools (`app/mcp/tools.py`) read through the Panel's own
  functions, with the person's rights and no secret's value, and act only
  on test servers with the person's buttons less the destructive ones, into
  the same queue; such a command and its run say `via: mcp`.
- `frontend/` -- the page (DM-151): Vue with `vue-router`, `pinia` and
  `vue-i18n`, the blank's form. `src/api/client.ts` -- the client of the
  API, made per application and provided (no module state), sending the
  session cookie (`credentials: 'include'`) and reading the one form of
  errors; a 401 drops the person and shows the sign-in. Pages: `/login` --
  the button to the API's `/auth/telegram/start` (an invite link
  `/login?invite=<token>` hands its token on) and a refused sign-in from the
  fragment `#reason=<code>[&telegram_id=<id>]`; `/me` -- the person of
  `/api/v1/me`, and sign-out. The API answers CORS with credentials to the frontend's origin
  alone and refuses a changing request to `/api/v1/` or `/auth/logout` from
  any other origin (`app/core/origin.py`).
- The page in general: it reads `/config.json`, which its container
  renders from `API_BASE_URL` at start; the image carries no instance value.
  Its colors, fonts and logo are CSS custom properties (`src/theme.css`). Its
  texts are built in, in English alone (`src/texts/en.json`; DM-323, the
  owner's word): `languages: [en]` in `primer.yaml`, and an instance's
  passport names `languages: [en]`, `default_language: en`. Every input and
  every confirmation is a window in the middle of the screen
  (`src/components/ModalWindow.vue`).
- `probes/` -- checks of the built images and of the live stack against the
  machine's conformance; they need docker.

Tests of the backend need Postgres and Redis: `DATABASE_URL` of a database
whose name ends with `_test`, and `REDIS_URL` of Redis database 15.

CI (`.github/workflows/ci.yml`) runs four jobs: backend, frontend, image
(the probes) and check (`primer.yaml` through the machine's loader,
`pridem check` of the repository, the pins of the images). The machine is
release v0.1.35, `PRIDEM_COMMIT` in the workflow.
