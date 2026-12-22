import { NOW, SERVER_ID, type Json, type World } from '../answers'

// What the fixtures are built of (FIX DM-344): a world -- every answer of the
// API the server's page asks -- from a few words of a set: its stacks, their
// containers, its slots, its keys. Every name here is made up and stands for
// nothing: the page must draw whatever names the server gives.

export const PROJECT = {
  id: 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee',
  slug: 'orbit',
  name: 'Orbit',
  kind: 'product',
}
export const ME_ID = '99999999-8888-4777-8666-555555555555'

const now = Date.parse(NOW)
// a moment so many minutes before the pictures are taken
export const before = (minutes: number): string =>
  new Date(now - minutes * 60_000).toISOString().replace('.000Z', 'Z')
export const after = (minutes: number): string => before(-minutes)
// a run's id, as the machine writes it
export const runId = (minutes: number, tail = 'ab12'): string => `${before(minutes)}-${tail}`
export const COMMAND = (n: number): string =>
  `cccccccc-0000-4000-8000-${String(n).padStart(12, '0')}`

const EVERY = [
  'doctor',
  'start',
  'stop',
  'restart',
  'install',
  'update',
  'deploy',
  'rollback',
  'reinstall',
  'destroy',
  'db',
  'backup',
  'restore',
  'seed',
  'gc',
  'ssl',
  'test',
  'verb',
  'logs-find',
  'logs-tail',
  'stop-run',
]
function button(verb: string, extra: Record<string, Json> = {}): Json {
  return {
    verb,
    preset: {},
    schema: { type: 'object', properties: {} },
    positionals: [],
    sure: false,
    name: verb === 'reinstall' || verb === 'destroy' ? 'always' : 'never',
    destructive_options: verb === 'db' ? { action: ['restore', 'reset'] } : {},
    sure_below: null,
    ...extra,
  }
}
// the buttons of a person who may everything; `machines` -- the releases of
// the machine the Panel knows
export function verbs(machines: string[], only: string[] = EVERY): Json[] {
  return [
    ...only.map((verb) => button(verb)),
    button('self-update', {
      schema: { type: 'object', properties: { tag: { type: 'string', enum: machines } } },
      sure_below: 'tag',
      releases: { at: before(40), said: null },
    }),
  ]
}

export interface Container {
  service: string
  state?: string
  health?: string
  // a one-off job: when it last ended well, or never
  job?: { last?: string }
}
export interface StackOf {
  stack: string
  release: string
  containers: Container[]
  warnings?: string[] | null
}
export function stack(of: StackOf): Json {
  const services = of.containers.map((c) => ({
    service: c.service,
    state: c.state ?? 'running',
    health: c.health ?? 'healthy',
  }))
  return {
    stack: of.stack,
    release: of.release,
    services,
    entries: [
      {
        entry: of.stack,
        persistent: false,
        database: true,
        services,
        jobs: of.containers
          .filter((c) => c.job)
          .map((c) => ({
            job: c.service,
            service: c.service,
            ...(c.job?.last ? { last: { result: 'green', at: c.job.last } } : {}),
          })),
      },
    ],
    warnings: of.warnings === undefined ? [] : of.warnings,
    warnings_read: true,
  }
}

export const up = (...names: string[]): Container[] => names.map((service) => ({ service }))

export const PARTS: Json[] = [
  { part: 'agent', state: 'active' },
  { part: 'timer:gc', state: 'active', next_at: after(16 * 60) },
  { part: 'timer:ssl_renew', state: 'active', next_at: after(16 * 60 + 14) },
  { part: 'timer:backup', state: 'active', next_at: after(18 * 60) },
  { part: 'edge', state: 'running' },
  { part: 'egress', state: 'running' },
]

export function slot(name: string, repo: string, commit: string): Json {
  return {
    slot: name,
    repo,
    ref: 'main',
    kind: 'branch',
    release: `${repo}@${commit.slice(0, 12)}`,
    remote: { head: { commit, committed_at: before(26 * 60) }, tags: [] },
  }
}

export function tag(name: string, days: number): Json {
  return { tag: name, commit: 'a'.repeat(40), tagged_at: before(days * 24 * 60) }
}

export interface Head {
  name: string
  role: string
  machine: string
  stacks: Json[]
  product: Json | null
  services: Json[]
  brand: Json[]
  extra?: Record<string, Json>
}
export function head(of: Head): Json {
  return {
    id: SERVER_ID,
    name: of.name,
    role: of.role,
    project: PROJECT,
    connected: true,
    heartbeat_at: before(0.4),
    ip: '203.0.113.42',
    machine_version: of.machine,
    machine_release: of.machine,
    verdict: null,
    stacks: of.stacks,
    health: null,
    ssl: {
      mode: 'letsencrypt',
      expires: '2027-03-14T00:00:00Z',
      renews_from: '2027-02-12T00:00:00Z',
    },
    measured_at: before(1),
    reasons: [],
    resources: {
      disk: [{ path: '/', total_bytes: 29e9, free_bytes: 8.7e9 }],
      memory: { total_bytes: 3.8e9, available_bytes: 1.2e9 },
    },
    machine_update: null,
    components:
      of.product === null
        ? null
        : {
            machine: { version: of.machine },
            product: of.product,
            brand: of.brand,
            services: of.services,
          },
    machine_parts: PARTS,
    ...(of.extra ?? {}),
  }
}

export interface RunOf {
  minutes: number
  verb: string
  took?: number
  args?: Record<string, Json>
  // DM-249: 'assistant' -- the person's command through an AI assistant
  by?: 'you' | 'timer' | 'assistant'
  result?: string
  running?: boolean
  steps?: Json[]
}
export function run(of: RunOf): Json {
  return {
    run_id: runId(of.minutes),
    verb: of.verb,
    started_at: before(of.minutes + (of.took ?? 1)),
    ended_at: of.running ? null : before(of.minutes),
    outcome: null,
    verdict: of.running ? null : { result: of.result ?? 'green', verified: true },
    running: of.running ?? false,
    started_by:
      of.by === 'timer'
        ? { kind: 'timer', via: null }
        : {
            kind: 'person',
            user_id: ME_ID,
            name: 'Dana',
            via: of.by === 'assistant' ? 'mcp' : 'panel',
          },
    args: of.args ?? null,
    findings: of.steps ? { steps: of.steps, doctor_diff: null, incomplete: [] } : null,
  }
}

export const field = (path: string, value: Json): Json => ({ path: path.split('.'), value })
export const secret = (
  stackName: string,
  key: string,
  value: string | null = 'kept-in-the-open',
): Json => ({
  stack: stackName,
  key,
  state: value === null ? 'empty' : 'set',
  value,
})
export function passport(fields: Json[], secrets: Json[], version = 12, applied = 12): Json {
  return {
    state: 'ready',
    base: version,
    version,
    fields,
    secrets,
    tls: [],
    rules: [],
    problems: [],
    apply: { version: applied, state: applied === version ? 'applied' : 'pending' },
    copy: { version, behind: false, error: null, next_at: null },
    store: 'ops-store',
    panel_key: 'age1examplekeyofthepanel',
    checks: [],
  }
}

export const verb = (
  stackName: string,
  name: string,
  args: string[] = [],
  destructive = false,
): Json => ({
  stack: stackName,
  name,
  args,
  roles: null,
  destructive,
})
export function declared(ref: string, verbsOf: Json[], services?: Json[]): Json {
  return {
    ref,
    state: 'read',
    run_id: null,
    fact: {
      ref,
      commit: 'b'.repeat(40),
      domains: [],
      options: [],
      asked: [],
      params: [],
      verbs: verbsOf,
      ...(services ? { services } : {}),
    },
  }
}

export function world(of: Partial<World> & Pick<World, 'server'>): World {
  return {
    me: {
      user: { id: ME_ID, telegram_id: 7000000001, first_name: 'Dana', username: 'dana' },
      is_superadmin: true,
      projects: [],
      panel_grants: [],
      store: 'ops-store',
    },
    runs: [],
    commands: [],
    command: {},
    keyWait: null,
    verbs: verbs(['v0.1.30']),
    releases: { root: null, current: null, previous: null, deployed: [] },
    copies: [],
    passport: passport([], []),
    declared: null,
    declaredOf: {},
    tags: { tags: [], live: true, said: null },
    changes: {
      version: 12,
      applied: 12,
      state: 'applied',
      changes: [],
      running: null,
      reached: {},
    },
    apply: { status: 409, class: 'conflict', message: 'not in this picture' },
    auto: { status: 404 },
    backups: { store: true, own: [], others: [] },
    connect: { status: 404 },
    run: {},
    stream: {},
    seen: null,
    ...of,
  }
}

// every warning of the head seen already: the window of new ones stays shut
export function seenAll(server: Json): Record<string, string[]> {
  const stacks =
    (server as { stacks?: { stack: string; warnings?: string[] | null }[] }).stacks ?? []
  return Object.fromEntries(stacks.map((s) => [s.stack, s.warnings ?? []]))
}
