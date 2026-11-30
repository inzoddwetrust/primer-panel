// A server of the fleet as the API gives it (GET /api/v1/servers, DM-154):
// every field is what the box sent, null when there is no data; `reasons` --
// why it is red, a closed list of the API; the API gives the order.

export interface FleetServer {
  id: string
  name: string
  role: string
  project: { id: string; slug: string; name: string; kind: string }
  heartbeat_at: string | null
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
              jobs?: { job: string; last?: { result: string; at: string } }[] | null
            }[]
          | null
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
        kind: 'branch' | 'tag'
        instance?: string
        remote: Remote | Unmeasured
      }
    | Unmeasured
  brand: {
    slot: string
    repo: string
    ref: string
    kind: 'branch' | 'tag'
    release: string | Unmeasured
    remote: Remote | Unmeasured
  }[]
  services:
    | { stack: string; release: string | Unmeasured; locked: string | Unmeasured; tried: boolean }[]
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
}
