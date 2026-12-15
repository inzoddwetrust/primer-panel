// A server's connection by its passport (DM-241), as the API gives it: the
// server, waiting for its box or registered; the one command -- only in the
// answer that made its token (shown once); until when that command holds;
// the `install` the Panel queued for the box once it registered; whether the
// server came running (DM-317) -- no `install` is ever queued for it.

export interface Connection {
  server: { id: string; name: string; role: string }
  state: 'waiting' | 'registered'
  command: string | null
  expires_at: string | null
  registered_at: string | null
  install: string | null
  running: boolean
}

// A connection of a server that runs already (DM-317): its token's id (never
// the token), the one command -- only in the answer that made the token --
// until when it holds, and the server once the box's passport has made it.
export interface Running {
  token: string
  command: string | null
  expires_at: string
  connection: Connection | null
}
