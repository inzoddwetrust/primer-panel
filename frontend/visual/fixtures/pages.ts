import { SERVER_ID, type Json, type World } from '../answers'
import { ME_ID, PROJECT, before, head, run, runId, stack, up, world, COMMAND } from './build'

// The worlds of the pages beside the server's (FIX DM-344): the fleet, the
// projects, a project with its people, the admins, the person, the sign-in,
// a server being added, a run and a command. Every name is made up.

const SECOND = {
  id: 'bbbbbbbb-cccc-4ddd-8eee-ffffffffffff',
  slug: 'harbor',
  name: 'Harbor',
  kind: 'product',
}
const PROJECTS: Json[] = [
  { ...PROJECT, repo: 'example-org/orbit', archived_at: null },
  { ...SECOND, repo: 'example-org/harbor', archived_at: null },
]
const PERMISSIONS = {
  permissions: [
    'deploy_test',
    'deploy_prod',
    'seeds',
    'db',
    'passport',
    'destructive',
    'project_verbs',
    'servers',
    'people',
  ],
}

const person = (n: number, first: string, username: string | null): Json => ({
  id: `dddddddd-0000-4000-8000-${String(n).padStart(12, '0')}`,
  telegram_id: 7000000000 + n,
  first_name: first,
  username,
})
const MEMBERS: Json[] = [
  {
    user: person(2, 'Mira', 'mira'),
    is_admin: true,
    permissions: PERMISSIONS.permissions,
    effective: PERMISSIONS.permissions,
  },
  {
    user: person(3, 'Tomas', 'tomas_k'),
    is_admin: false,
    permissions: ['deploy_test', 'seeds', 'passport'],
    effective: ['deploy_test', 'seeds', 'passport'],
  },
  {
    user: person(4, 'Ines', null),
    is_admin: false,
    permissions: ['deploy_test', 'deploy_prod', 'db'],
    effective: ['deploy_test', 'deploy_prod', 'db'],
  },
  {
    user: person(5, 'A person with quite a long first name', 'a_long_username_too'),
    is_admin: false,
    permissions: ['deploy_test'],
    effective: ['deploy_test'],
  },
]
const INVITES: Json[] = [
  {
    id: 'eeeeeeee-0000-4000-8000-000000000001',
    is_admin: false,
    permissions: ['deploy_test', 'seeds'],
    expires_at: '2026-12-24T09:00:00Z',
    used_at: null,
    revoked_at: null,
  },
  {
    id: 'eeeeeeee-0000-4000-8000-000000000002',
    is_admin: true,
    permissions: [],
    expires_at: '2026-12-22T09:00:00Z',
    used_at: null,
    revoked_at: null,
  },
]

const sid = (n: number): string => `1111111${n}-2222-4333-8444-555555555555`
function fleetServer(
  n: number,
  name: string,
  role: string,
  project: Json,
  extra: Record<string, Json> = {},
): Json {
  const release = `v1.${n}.0`
  return {
    ...(head({
      name,
      role,
      machine: 'v0.1.30',
      stacks: [
        stack({ stack: 'orbit', release, containers: up('app', 'frontend', 'postgres') }),
        stack({ stack: 'relay', release: 'v4.6.0', containers: up('relay', 'worker') }),
      ],
      product: { stack: 'orbit', ref: release, version: release, commit: 'ceaf412' },
      services: [],
      brand: [],
    }) as Record<string, Json>),
    id: n === 1 ? SERVER_ID : sid(n),
    project,
    ...extra,
  }
}
const FLEET: Json[] = [
  fleetServer(1, 'aster', 'test', PROJECT),
  fleetServer(2, 'birch', 'prod', PROJECT, {
    verdict: {
      run_id: runId(300),
      verb: 'update',
      result: 'green',
      finished: before(300),
      verified: true,
    },
  }),
  fleetServer(3, 'cedar-with-a-rather-long-name-01', 'test', PROJECT, {
    heartbeat_at: before(190),
    reasons: ['no-heartbeat'],
  }),
  fleetServer(4, 'dune', 'prod', SECOND, {
    stacks: [
      stack({
        stack: 'harbor',
        release: 'v2.3.1',
        containers: [
          { service: 'app' },
          { service: 'queue', state: 'restarting', health: 'unhealthy' },
        ],
      }),
    ],
    reasons: ['service-unhealthy'],
    health: { healthy: 1, unhealthy: 1, starting: 0, none: 0 },
  }),
  fleetServer(5, 'elm', 'test', SECOND, {
    connected: false,
    heartbeat_at: null,
    stacks: null,
    components: null,
    resources: null,
    ssl: null,
    measured_at: null,
    machine_version: null,
  }),
]

const admin = {
  user: { id: ME_ID, telegram_id: 7000000001, first_name: 'Dana', username: 'dana' },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
  store: 'ops-store',
}

const USERS: Json[] = [admin.user, ...MEMBERS.map((m) => (m as { user: Json }).user)].map(
  (user) => ({
    ...(user as Record<string, Json>),
    created_at: '2026-11-01T09:00:00Z',
    deactivated_at: null,
  }),
)
const userId = (at: number): Json => (USERS[at] as { id?: Json } | undefined)?.id ?? null
const GRANTS: Json[] = [
  {
    id: 'grant-1',
    user_id: userId(1),
    grant: 'mcp',
    granted_by: ME_ID,
    granted_at: '2026-12-20T09:00:00Z',
    revoked_at: null,
  },
  {
    id: 'grant-0',
    user_id: userId(2),
    grant: 'mcp',
    granted_by: ME_ID,
    granted_at: '2026-12-10T09:00:00Z',
    revoked_at: '2026-12-12T09:00:00Z',
  },
]

const base = (extra: Record<string, Json>): World =>
  world({
    server: FLEET[0],
    me: admin,
    extra: {
      'GET /servers': FLEET,
      'GET /projects': PROJECTS,
      'GET /permissions': PERMISSIONS,
      // DM-249: the people of the Panel as GET /users gives them, and the
      // grants of the Panel -- one `mcp` in force, one revoked
      'GET /users': USERS,
      'GET /panel-grants': GRANTS,
      [`GET /projects/${PROJECT.id}`]: PROJECTS[0],
      [`GET /projects/${PROJECT.id}/members`]: MEMBERS,
      [`GET /projects/${PROJECT.id}/invites`]: INVITES,
      [`GET /projects/${PROJECT.id}/backups`]: { others: [] },
      // DM-235: the repositories the project reads -- its own first
      [`GET /projects/${PROJECT.id}/repos`]: [
        { repo: 'example-org/orbit', product: true },
        { repo: 'example-org/orbit-brand', product: false },
        { repo: 'example-org/relay', product: false },
      ],
      [`GET /projects/${SECOND.id}/repos`]: [{ repo: 'example-org/harbor', product: true }],
      [`GET /projects/${SECOND.id}`]: PROJECTS[1],
      [`GET /projects/${SECOND.id}/members`]: MEMBERS.slice(0, 2),
      [`GET /projects/${SECOND.id}/invites`]: [],
      [`GET /projects/${SECOND.id}/backups`]: { others: [] },
      ...extra,
    },
  })

// --- a run that ended well, a run that failed ---------------------------------
const STEPS = ['fetch_root', 'build', 'db_dump', 'db_migrate', 'finalize']
function lines(failedAt: number | null): Json[] {
  const out: Json[] = []
  let seq = 0
  STEPS.forEach((name, i) => {
    if (failedAt !== null && i > failedAt) return
    const step = { phase: 'main', stack: 'orbit', name, order: i + 1 }
    out.push({ seq: ++seq, event: 'step_started', ...step, index: i + 1, total: STEPS.length })
    out.push({
      seq: ++seq,
      event: 'log',
      at: before(36 - i),
      stack: 'orbit',
      name,
      line: `${name}: working`,
    })
    out.push(
      failedAt === i
        ? {
            seq: ++seq,
            event: 'step_finished',
            ...step,
            status: 'failed',
            reason: { code: 'migration_failed', exit_code: 1 },
            duration_s: 12.4,
          }
        : { seq: ++seq, event: 'step_finished', ...step, status: 'ok', duration_s: 20 + i * 31 },
    )
  })
  return out
}
function runPage(id: string, failedAt: number | null): Json {
  const steps = STEPS.filter((_, i) => failedAt === null || i <= failedAt).map((name, i) => ({
    phase: 'main',
    stack: 'orbit',
    name,
    status: failedAt === i ? 'failed' : 'ok',
    reason: failedAt === i ? { code: 'migration_failed', exit_code: 1 } : null,
    verify: null,
  }))
  return {
    ...(run({
      minutes: 30,
      verb: 'update',
      took: 7,
      args: { ref: 'v1.0.8' },
      // DM-249: the run that ended well came through an AI assistant
      by: failedAt === null ? 'assistant' : 'you',
    }) as object),
    run_id: id,
    server_name: 'aster',
    status: 'finished',
    verdict: {
      result: failedAt === null ? 'green' : 'red',
      exit_code: failedAt === null ? 0 : 1,
      finished: before(30),
      verified: true,
    },
    report_llm: null,
    repeat: { verb: 'update', args: { ref: 'v1.0.8' }, sure: false, name: false },
    last_seq: lines(failedAt).length,
    key_wait: null,
    machine_update: null,
    findings: { steps, doctor_diff: null, incomplete: [], acted: ['build'], warnings: [] },
    can_stop: false,
    can_key_check: false,
  }
}
export const RUN_OK = runId(30, 'aa11')
export const RUN_BAD = runId(30, 'bb22')
// DM-377: an installation that waits for its key, a look refused already
export const RUN_KEY = runId(3, 'cc33')
const keyLines = (): Json[] => [
  { ...(lines(null)[0] as object), name: 'deploy_key', stack: 'pridem-sources', index: 9 } as Json,
]
const keyRun = (): Json => ({
  ...(runPage(RUN_KEY, null) as object),
  verb: 'install',
  ended_at: null,
  outcome: null,
  status: 'running',
  verdict: null,
  findings: null,
  repeat: null,
  last_seq: 1,
  can_stop: true,
  can_key_look: true,
  key_wait: {
    run_id: RUN_KEY,
    repo: 'git@github.com:example/orbit.git',
    key: 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleExampleExampleExampleExampleExample01 aster 203.0.113.7',
    page: 'https://github.com/example/orbit/settings/keys',
    write: false,
    why: null,
    wait_s: null,
    again: false,
    at: before(3),
    state: 'waiting',
    reason: null,
    attempt: {
      at: before(1),
      attempt: 1,
      result: 'refused',
      answer: 'git@github.com: Permission denied (publickey).',
      next_s: null,
      left_s: null,
    },
  },
})
export const COMMAND_ID = COMMAND(7)
export const PROJECT_ID = PROJECT.id

export const pages = {
  plain: () => base({}),
  // nobody is signed in
  guest: (): World => ({ ...base({}), me: { status: 401, class: 'unauthorized' } }),
  runOk: (): World => ({
    ...base({}),
    run: { [RUN_OK]: runPage(RUN_OK, null) },
    stream: { [RUN_OK]: { lines: lines(null), status: 'finished' } },
  }),
  runBad: (): World => ({
    ...base({}),
    run: { [RUN_BAD]: runPage(RUN_BAD, 3) },
    stream: { [RUN_BAD]: { lines: lines(3), status: 'finished' } },
  }),
  runKey: (): World => ({
    ...base({}),
    run: { [RUN_KEY]: keyRun() },
    stream: { [RUN_KEY]: { lines: keyLines(), status: 'running' } },
  }),
  command: (): World => ({
    ...base({}),
    command: {
      [COMMAND_ID]: {
        id: COMMAND_ID,
        verb: 'update',
        state: 'queued',
        refusal: null,
        refusal_reason: null,
        run_id: null,
        taken_at: null,
        // DM-249: given through an AI assistant, for the person signed in
        requested_by: ME_ID,
        via: 'mcp',
      },
    },
  }),
}
