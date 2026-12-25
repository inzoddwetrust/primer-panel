// A server of the fleet as the API gives it (GET /api/v1/servers, DM-154):
// every field is what the box sent, null when there is no data; `reasons` --
// why it is red, a closed list of the API; the API gives the order.

export interface FleetServer {
  // DM-241: false -- the server waits for its box
  connected?: boolean
  // DM-246 (B4): the server runs on an older copy of its passport
  old_copy?: { running: number; newest: number; why: string | null } | null
  // DM-252: the destroy --all the server's removal waits for
  removal?: { command: string; state: string; run_id: string | null; result: string | null } | null
  id: string
  name: string
  role: string
  project: { id: string; slug: string; name: string; kind: string }
  heartbeat_at: string | null
  // DM-310: the address the box's heartbeat came from (the agent's X-Real-IP)
  ip?: string | null
  // DM-323: a green run that changes what runs ended after the box last
  // measured itself -- its components are "updating" until it does
  stale?: { until: string; verb: string } | null
  // DM-323: the checks of the machine the passport turns off (the card's)
  checks_off?: string[] | null
  // DM-406: the Panel's own server -- reinstalled with its product standing
  // alone (the card's)
  panel?: boolean | null
  machine_version: string | null
  machine_release: string
  verdict: {
    run_id: string
    verb: string
    result: string
    finished: string
    verified: boolean
  } | null
  // DM-221: the containers of a stack -- null: unmeasured
  stacks:
    | {
        stack: string
        release: string | null
        services: { service: string; state: string; health: string }[] | null
        // DM-229: its entries, each with its containers -- null: unmeasured
        entries?:
          | {
              entry: string
              persistent: boolean
              services: { service: string; state: string; health: string }[] | null
              // DM-238: the entry has a database; null -- unmeasured or unsaid
              database?: boolean | null
              // DM-238: its one-shot jobs, each with its last good end
              jobs?:
                { job: string; service: string; last?: { result: string; at: string } }[] | null
            }[]
          | null
        // DM-338 (protocol 1.19): what the stack's /health warns of -- null:
        // not known (it did not answer); `warnings_read` -- the box says them
        warnings?: string[] | null
        warnings_read?: boolean
      }[]
    | null
  health: { healthy: number; unhealthy: number; starting: number; none: number } | null
  ssl: { mode: string; expires: string; renews_from: string | null } | null
  measured_at: string | null
  reasons: string[]
  // DM-221: what the box measured of itself; the last machine update
  resources: {
    disk: { path: string; total_bytes: number; free_bytes: number }[]
    memory: { total_bytes: number; available_bytes: number } | null
  } | null
  machine_update: MachineUpdate | null
  // DM-238: the components as the machine says them, and its parts; absent
  // or null -- a machine that does not say them
  components?: Components | null
  machine_parts?: MachinePart[] | Unmeasured | null
}

// The machine's own form (box-state, DM-237 + DM-231): a part it could not
// measure is `{unmeasured: code}`.
export interface Unmeasured {
  unmeasured: string
}
export interface Remote {
  head?: { commit: string; committed_at: string }
  tags: { tag: string; commit: string; tagged_at: string }[]
}
export interface Components {
  machine: { version: string }
  product:
    | {
        stack: string
        release: string | Unmeasured
        ref: string
        // DM-252 (the machine's DM-248): a test box takes any ref
        kind: 'branch' | 'tag' | 'commit'
        instance?: string
        // DM-241: the run that put the instance on the server
        instance_set?: { at: string; run_id: string; via: string; command?: string }
        remote: Remote | Unmeasured
      }
    | Unmeasured
  brand: {
    slot: string
    repo: string
    ref: string
    // DM-375 (the machine's DM-354): a package on a commit of a test server --
    // its release `<repo>@<commit12>`, shown by its short hash
    kind: 'branch' | 'tag' | 'commit'
    release: string | Unmeasured
    remote: Remote | Unmeasured
  }[]
  services:
    | {
        stack: string
        release: string | Unmeasured
        locked: string | Unmeasured
        tried: boolean
        // DM-326 (the machine v0.1.29): of `tried`, the passport's version
        by_passport?: boolean
        // DM-326 (the machine v0.1.30): the newest version in the product's
        // range, X.Y.Z -- null: not known
        newest?: string | null
      }[]
    | Unmeasured
}
export interface MachinePart {
  part: string
  state: string
  next_at?: string
}

export function measured<T>(value: T | Unmeasured | null | undefined): value is T {
  return (
    value !== null &&
    value !== undefined &&
    !(typeof value === 'object' && 'unmeasured' in (value as object))
  )
}

// A green verified self-update: from what (null -- not known) to what (DM-221).
export interface MachineUpdate {
  from: string | null
  to: string | null
  run_id: string
}

// Who started a run (DM-221): a person of the Panel, or the machine's way.
export interface StartedBy {
  kind: 'person' | 'timer' | 'console' | 'panel' | 'unknown'
  user_id?: string | null
  name?: string | null
  // DM-249: how the person's command came -- a button of the Panel, or an AI
  // assistant acting for the person (the Panel's /mcp); null -- no person
  via?: 'panel' | 'mcp' | null
}

// The mark of a deed an AI assistant did for a person (DM-249): after the
// person, "· via AI assistant"; a button of the Panel has no mark.
export function viaMark(
  who: string,
  via: string | null | undefined,
  t: (key: string) => string,
): string {
  if (via !== 'mcp') return who
  return who ? `${who} · ${t('w.by.mcp')}` : t('w.by.mcp')
}

// A machine behind the Panel's release is an update to make, not a server
// that does not work (DM-241, the live check of v0.1.5): the reason of the API
// stays, the page shows it apart -- "есть обновление" -- and counts no such
// server out of the working ones.
export const UPDATE_REASON = 'machine-behind'

// The server ran its machine's update green and the box has not measured
// itself since (its full form is older than the run's end): the version it
// says is the old one; the page says "обновлено, ждём свежих данных".
export function awaitingFresh(server: FleetServer): boolean {
  const update = server.machine_update
  const verdict = server.verdict
  if (!update || verdict === null || verdict.run_id !== update.run_id) return false
  if (verdict.result !== 'green') return false
  return (
    server.measured_at === null || Date.parse(server.measured_at) < Date.parse(verdict.finished)
  )
}

// The reasons that need a person: every reason but an update of the machine,
// and none of the machine while its fresh data are awaited.
export function attentionOf(server: FleetServer): string[] {
  return server.reasons.filter((reason) => reason !== UPDATE_REASON)
}

// The machine has a newer release to take, as the page says it.
export function updateDue(server: FleetServer): boolean {
  return server.reasons.includes(UPDATE_REASON) && !awaitingFresh(server)
}

// DM-338: the warnings of a stack, as its card says them -- none said (a box
// that does not say them, or no stack), not known, or the lines.
export type Warned = { known: false } | { known: true; lines: string[] }

export function warnedOf(server: FleetServer, stack: string): Warned | null {
  const part = (server.stacks ?? []).find((s) => s.stack === stack)
  if (!part?.warnings_read) return null
  return part.warnings === null || part.warnings === undefined
    ? { known: false }
    : { known: true, lines: part.warnings }
}
