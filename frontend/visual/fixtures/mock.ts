import { type Json, type World } from '../answers'
import {
  COMMAND,
  after,
  before,
  declared,
  field,
  head,
  passport,
  run,
  runId,
  secret,
  seenAll,
  slot,
  stack,
  tag,
  up,
  verb,
  verbs,
  world,
} from './build'

// The set shaped as the approved mock-up draws it: a product of seven
// containers (one a one-off job that has not run), a service of six, a
// service of two with one warning, the machine's six parts, three slots of
// packages; a test server with its auto-update, six product commands, four
// lines of history. The names are made up.

const PRODUCT = 'orbit'
const RELAY = 'relay'
const LEDGER = 'ledger'
const BRANCH = 'main-line'

interface Of {
  role?: string
  // the versions out of the product, newest first
  out?: string[]
  // what `ledger` runs, and the newest of its range
  ledger?: string
  ledgerNewest?: string | null
  extra?: Record<string, Json>
}

function server(of: Of = {}): Json {
  const out = of.out ?? ['v1.0.7', 'v1.0.6']
  const ledger = of.ledger ?? 'v0.9.0'
  return head({
    name: 'aster',
    role: of.role ?? 'test',
    machine: '0.1.30',
    stacks: [
      stack({
        stack: PRODUCT,
        release: 'v1.0.7',
        containers: [
          ...up('app', 'frontend', 'postgres', 'redis', 'redis-test', 'storage'),
          { service: 'storage-init', state: 'exited', health: 'none', job: {} },
        ],
      }),
      stack({
        stack: RELAY,
        release: 'v4.6.0',
        containers: up(
          'relay-app',
          'relay-auth',
          'relay-consumer',
          'relay-worker',
          'relay-postgres',
          'relay-redis',
        ),
      }),
      stack({
        stack: LEDGER,
        release: ledger,
        containers: up('app', 'postgres'),
        warnings: [
          'Connection key "north-1" is not in this instance\'s profile and is ignored. Remove it from the secrets.',
        ],
      }),
    ],
    product: {
      stack: PRODUCT,
      release: 'v1.0.7',
      ref: BRANCH,
      kind: 'branch',
      remote: { tags: out.map((name, at) => tag(name, at + 1)) },
    },
    services: [
      { stack: RELAY, release: 'v4.6.0', locked: 'v4.6.0', tried: false, newest: '4.6.0' },
      {
        stack: LEDGER,
        release: ledger,
        locked: 'v0.9.0',
        tried: ledger !== 'v0.9.0',
        by_passport: ledger !== 'v0.9.0',
        newest: of.ledgerNewest === undefined ? ledger.replace(/^v/, '') : of.ledgerNewest,
      },
    ],
    brand: [
      slot('skin', 'aster-pack', 'ceaf4120aa11bb22cc33dd44ee55ff6677889900'),
      slot('texts', 'aster-pack', 'ceaf4120aa11bb22cc33dd44ee55ff6677889900'),
      slot('ledger-config', 'aster-pack', 'ceaf4120aa11bb22cc33dd44ee55ff6677889900'),
    ],
    ...(of.extra ? { extra: of.extra } : {}),
  })
}

const COMMANDS = [
  verb(PRODUCT, 'set-role', ['user', 'role']),
  verb(PRODUCT, 'count-rows'),
  verb(PRODUCT, 'check-storage'),
  verb(PRODUCT, 'signature-stats'),
  verb(RELAY, 'outbox-list-stuck'),
  verb(RELAY, 'outbox-requeue-all', [], true),
]

const FIELDS = [
  field('server.name', 'aster'),
  field('server.role', 'test'),
  field('domains.frontend', 'aster.example'),
  field('domains.api', 'api.aster.example'),
  field('domains.pay', 'pay.aster.example'),
  field('domains.auth', 'auth.aster.example'),
  field('languages', ['en', 'ru', 'uk']),
  field('options', ['schools', 'calls', 'chat', 'ai', 'mail', 'signin', 'billing', 'ai-signin']),
  field('policies.backup.enabled', true),
  field('product.ref', BRANCH),
  field(`params.${PRODUCT}.CURRENCY`, 'uah'),
  field(`params.${PRODUCT}.TIMEZONE`, 'Europe/Kyiv'),
  field(`params.${PRODUCT}.CALLS_ACCOUNT_ID`, 'Fg0r_gQsQu-mLUbEHGRnhg'),
  field(`params.${RELAY}.MAIL_DOMAIN`, 'mail.aster.example'),
  field(`params.${RELAY}.MAIL_FROM_ADDRESS`, 'noreply@mail.aster.example'),
  field(`params.${RELAY}.SIGNIN_CLIENT_HOSTS`, 'one.example, two.example'),
  field(`params.${LEDGER}.LEDGER_PROFILE`, 'ua-test'),
  field('packages.skin.ref', 'main'),
  field('packages.texts.ref', 'main'),
  field('packages.ledger-config.ref', 'main'),
]
const SECRETS = [
  secret(PRODUCT, 'CALLS_CLIENT_SECRET', 'q8Zr1vT0mN4xK7pL2sD9'),
  secret(RELAY, 'CHAT_BOT_TOKEN', '7000000001:AAExampleExampleExampleExample'),
  secret(RELAY, 'AI_KEY_SETS', '[{"name":"first"},{"name":"second"},{"name":"third"}]'),
  secret(LEDGER, 'LEDGER_CONNECTION_SECRETS', '{"north-1":"…","south-2":"…"}'),
]

const HISTORY = [
  run({ minutes: 538, verb: 'update', took: 7, args: { ref: 'v1.0.7' } }),
  run({ minutes: 539, verb: 'self-update', args: { tag: 'v0.1.30' } }),
  run({ minutes: 360, verb: 'backup', by: 'timer' }),
  run({ minutes: 24 * 60 + 300, verb: 'update', args: { component: 'brand' }, by: 'assistant' }),
]

const AUTO = {
  token: 'au_3f9c1d7b2a6e4c8f',
  branch: BRANCH,
  daily_at: '06:00',
  address: 'https://api.panel.test/api/v1/auto-update/aster',
  last: { state: 'done', reason: null, commit: 'ceaf4120aa11bb22', run_url: null },
}
const BACKUPS = {
  store: true,
  own: [
    {
      id: 'b1',
      made_at: before(360),
      bytes: 412e6,
      databases: 3,
      volumes: 1,
      server: null,
      place: 'store',
    },
    {
      id: 'b2',
      made_at: before(360 + 24 * 60),
      bytes: 409e6,
      databases: 3,
      volumes: 1,
      server: null,
      place: 'store',
    },
  ],
  others: [],
}

function base(of: Of = {}, more: Partial<World> = {}): World {
  const found = server(of)
  return world({
    server: found,
    seen: seenAll(found),
    runs: HISTORY,
    verbs: verbs(['v0.1.29', 'v0.1.30']),
    releases: {
      root: PRODUCT,
      current: { release: 'v1.0.7', at: before(538), run_id: runId(538) },
      previous: { release: 'v1.0.6', at: before(9000), run_id: runId(9000) },
      deployed: ['v1.0.7', 'v1.0.6'],
    },
    passport: passport(FIELDS, SECRETS),
    declared: declared('v1.0.7', COMMANDS),
    tags: { tags: of.out ?? ['v1.0.7', 'v1.0.6'], live: true, said: null },
    auto: AUTO,
    backups: BACKUPS,
    ...more,
  })
}

// --- the update going: step 4 of 5 --------------------------------------------
const STEPS = ['fetch_root', 'build', 'db_dump', 'db_migrate', 'finalize']
const RUN = runId(3, 'c0de')
function linesTo(at: number, failed = false): Json[] {
  const lines: Json[] = []
  let seq = 0
  STEPS.slice(0, at).forEach((name, i) => {
    const step = { phase: 'main', stack: PRODUCT, name, order: i + 1 }
    lines.push({ seq: ++seq, event: 'step_started', ...step, index: i + 1, total: STEPS.length })
    if (i < at - 1)
      lines.push({
        seq: ++seq,
        event: 'step_finished',
        ...step,
        status: 'ok',
        duration_s: [20, 720, 40, 60][i] ?? 20,
      })
    else if (failed) {
      lines.push({ seq: ++seq, event: 'step_finished', ...step, status: 'failed', reason: REASON })
    }
  })
  return lines
}
const REASON = { code: 'build:edition-missing', service: LEDGER }
const RUNNING = { command_id: COMMAND(1), run_id: RUN }

export const mock = {
  // as the mock-up's main page: all up to date
  plain: (): World => base(),
  // "Update 1": a newer version of the product and of one part
  newer: (): World => base({ out: ['v1.0.8', 'v1.0.7'], ledgerNewest: '0.9.1' }),
  // "Update 2": the part was updated by itself; the new version puts it back
  choose: (): World =>
    base(
      { out: ['v1.0.8', 'v1.0.7'], ledger: 'v0.9.1' },
      {
        declaredOf: {
          'v1.0.8': declared('v1.0.8', COMMANDS, [
            { stack: RELAY, locked: '4.7.0', installed: '4.6.0' },
            { stack: LEDGER, locked: '0.9.0', installed: '0.9.1' },
          ]),
          [BRANCH]: declared(BRANCH, COMMANDS, []),
        },
      },
    ),
  // "Update 3", "Update 4": the update goes, step 4 of 5
  going: (): World =>
    base(
      { out: ['v1.0.8', 'v1.0.7'] },
      {
        changes: {
          version: 13,
          applied: 12,
          state: 'pending',
          changes: [],
          running: RUNNING,
          reached: {},
        },
        stream: { [RUN]: { lines: linesTo(4) } },
        commands: [],
      },
    ),
  // "Update 4": done -- the stream ends, the run is green
  done: (): World =>
    base(
      { out: ['v1.0.8', 'v1.0.7'] },
      {
        changes: {
          version: 13,
          applied: 12,
          state: 'pending',
          changes: [],
          running: RUNNING,
          reached: {},
        },
        stream: { [RUN]: { lines: linesTo(5), status: 'finished' } },
        run: {
          [RUN]: {
            run_id: RUN,
            status: 'finished',
            verdict: { result: 'green', exit_code: 0, finished: before(1), verified: true },
            findings: {
              steps: STEPS.map((name) => ({
                phase: 'main',
                stack: PRODUCT,
                name,
                status: 'ok',
                reason: null,
                verify: null,
              })),
              doctor_diff: null,
              incomplete: [],
            },
          },
        },
        after: {
          changes: {
            version: 13,
            applied: 13,
            state: 'applied',
            changes: [],
            running: null,
            reached: {},
          },
        },
      },
    ),
  // "Update 4": stopped -- the last update of the history is red, with why
  stopped: (): World =>
    base(
      { out: ['v1.0.8', 'v1.0.7'] },
      {
        runs: [
          run({
            minutes: 12,
            verb: 'update',
            took: 4,
            result: 'red',
            args: { ref: 'v1.0.8' },
            steps: [
              {
                phase: 'main',
                stack: PRODUCT,
                name: 'fetch_root',
                status: 'ok',
                reason: null,
                verify: null,
              },
              {
                phase: 'main',
                stack: LEDGER,
                name: 'build',
                status: 'failed',
                reason: REASON,
                verify: null,
              },
            ],
          }),
          ...HISTORY,
        ],
      },
    ),
  // the strip "N changes not applied" and, by its button, the window
  pending: (): World =>
    base(
      {},
      {
        passport: passport(FIELDS, SECRETS, 14, 12),
        changes: {
          version: 14,
          applied: 12,
          state: 'pending',
          changes: [
            { component: PRODUCT, now: 'v1.0.7', will: 'v1.0.8' },
            { component: `service ${LEDGER}`, now: '0.9.1', will: '0.9.0', lower: true },
          ],
          running: null,
          reached: {},
        },
      },
    ),
  // an apply queued, not taken yet: the strip waits for the server
  applying: (): World =>
    base(
      {},
      {
        changes: {
          version: 14,
          applied: 12,
          state: 'pending',
          changes: [],
          running: { command_id: COMMAND(2), run_id: null },
          reached: {},
        },
        command: {
          [COMMAND(2)]: { id: COMMAND(2), verb: 'update', state: 'queued', run_id: null },
        },
        commands: [
          {
            id: COMMAND(2),
            verb: 'update',
            state: 'queued',
            requested_by: 'someone',
            via: 'panel',
            requested_at: before(1),
            run_id: null,
          },
        ],
      },
    ),
  // a warning this browser has not seen: its window
  warned: (): World => ({ ...base(), seen: null }),
  prod: (): World => base({ role: 'prod' }, { auto: { status: 404 } }),
  loading: (): World => ({ ...base(), server: 'never' }),
  missing: (): World => ({
    ...base(),
    server: { status: 404, class: 'not_found', message: 'no such server' },
  }),
  failing: (): World => ({
    ...base(),
    server: { status: 500, class: 'internal', message: 'the database did not answer' },
  }),
  waiting: (): World => {
    const found = head({
      name: 'aster',
      role: 'test',
      machine: '0.1.30',
      stacks: [],
      product: null,
      services: [],
      brand: [],
      extra: {
        connected: false,
        heartbeat_at: null,
        ip: null,
        stacks: null,
        machine_parts: null,
        resources: null,
        ssl: null,
      },
    })
    return world({
      server: found,
      connect: {
        server: { id: 'x', name: 'aster', role: 'test' },
        state: 'waiting',
        command: 'curl -fsSL https://panel.example/connect.sh | sudo bash -s -- TOKEN',
        expires_at: after(30),
        registered_at: null,
        install: null,
        running: false,
      },
    })
  },
}
