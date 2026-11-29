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
