// What the Panel's API says to one request, out of a fixture: the same
// answers for the probe of the look (./api.ts, in Playwright) and for the
// page of the review (../review, in the browser itself).

export const ORIGIN = 'https://api.panel.test'
export const SERVER_ID = '11111111-2222-4333-8444-555555555555'
// the moment every picture is taken at (UTC)
export const NOW = '2026-12-21T09:00:00Z'

export type Json = unknown
// an answer of its own status: `{ status: 404 }` and the like
export interface Refusal {
  status: number
  class?: string
  message?: string
  beside?: Record<string, Json>
}
export function refusal(value: Json): value is Refusal {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as { status?: unknown }).status === 'number'
  )
}

export interface World {
  me: Json
  // the server's head; 'never' -- the API does not answer (the page loads)
  server: Json | Refusal | 'never'
  runs: Json[]
  commands: Json[]
  // a command by its id (the page follows it)
  command: Record<string, Json>
  keyWait: Json
  verbs: Json[]
  releases: Json
  copies: Json[]
  passport: Json
  // GET .../declared -- the installed version; POST by the ref asked
  declared: Json
  declaredOf: Record<string, Json>
  tags: Json
  changes: Json
  // the answer of POST .../passport/apply
  apply: Json | Refusal
  auto: Json | Refusal
  backups: Json
  connect: Json
  // a run's page by its id, and what its stream says
  run: Record<string, Json>
  stream: Record<string, { lines: Json[]; status?: string }>
  // once the page read the page of a run that ended: what the API says then
  after?: Partial<Pick<World, 'changes' | 'server' | 'runs'>>
  // the lines of each stack's warnings this browser has seen already (the
  // window of new warnings stays shut); null -- none seen
  seen: Record<string, string[]> | null
  // the answers of the other pages, by `METHOD /address` in full (the fleet,
  // the projects, the people): looked at before everything else
  extra?: Record<string, Json | Refusal>
}

// One answer: its status and its body, as JSON or as text.
export interface Said {
  status: number
  json?: Json
  text?: string
}

// What is kept between the requests of one page
export interface Told {
  // the addresses asked that the fixture has no answer for
  unknown: string[]
  // the page of a run that ended was read: `world.after` holds from now on
  ended: boolean
}

function said(value: Json | Refusal): Said {
  if (refusal(value)) {
    return {
      status: value.status,
      json: {
        error: { class: value.class ?? 'not_found', message: value.message ?? 'refused' },
        ...(value.beside ?? {}),
      },
    }
  }
  return { status: 200, json: value }
}

const NOWHERE: Said = {
  status: 599,
  json: { error: { class: 'not_found', message: 'no such address' } },
}

// The answer to `method` `path` (the address under /api/v1) with `body`;
// 'silent' -- the API never answers.
export function reply(
  world: World,
  told: Told,
  method: string,
  path: string,
  body: Json,
): Said | 'silent' {
  const server = `/servers/${SERVER_ID}`
  const rest = path.startsWith(server) ? path.slice(server.length) : null
  const key = `${method} ${rest ?? path}`

  const whole = `${method} ${path}`
  if (world.extra && whole in world.extra) return said(world.extra[whole] as Json)
  if (key === 'GET /me') return said(world.me)
  if (rest === null) {
    told.unknown.push(key)
    return NOWHERE
  }
  if (world.server === 'never') return 'silent' // the page loads
  if (refusal(world.server)) return said(world.server)
  const now = told.ended ? { ...world, ...world.after } : world

  const table: Record<string, Json | Refusal | undefined> = {
    'GET ': now.server,
    'GET /runs': now.runs,
    'GET /commands': world.commands,
    'GET /key-wait': world.keyWait,
    'GET /verbs': world.verbs,
    'GET /releases': world.releases,
    'GET /copies': world.copies,
    'GET /passport': world.passport,
    'GET /declared': world.declared,
    'GET /tags': world.tags,
    'GET /passport/changes': now.changes,
    'POST /passport/apply': world.apply,
    'GET /auto-update': world.auto,
    'GET /backups': world.backups,
    'GET /connect': world.connect,
  }
  if (key in table) return said(table[key] as Json)
  // DM-235: a brand slot's tags (`?slot=`) -- the fixture's tags, no head
  if (key.startsWith('GET /tags?slot=')) return said(world.tags)
  if (key === 'GET /ai') return { status: 200, text: 'the server, as text' }
  if (key === 'POST /declared') {
    const ref = String((body as { ref?: unknown } | null)?.ref ?? '')
    // a ref the fixture names no version for: the installed one's
    return said(world.declaredOf[ref] ?? world.declared)
  }
  if (key === 'PUT /passport/field') {
    const base = (world.passport as { version?: number } | null)?.version ?? 0
    return { status: 200, json: { version: base + 1 } }
  }
  const run = /^GET \/runs\/(.+)$/.exec(key)?.[1]
  if (run !== undefined && world.run[decodeURIComponent(run)] !== undefined) {
    if (world.after) told.ended = true
    return said(world.run[decodeURIComponent(run)])
  }
  // a run of the history the fixture wrote no page for: its row, as a page
  const row = (now.runs as { run_id: string; running: boolean }[]).find(
    (r) => r.run_id === decodeURIComponent(run ?? ''),
  )
  if (row !== undefined) {
    const { running, ...others } = row as Record<string, Json> & { running: boolean }
    return { status: 200, json: { ...others, status: running ? 'running' : 'finished' } }
  }
  const command = /^GET \/commands\/(.+)$/.exec(key)?.[1]
  if (command !== undefined && world.command[command] !== undefined) {
    return said(world.command[command])
  }
  told.unknown.push(key)
  return NOWHERE
}
