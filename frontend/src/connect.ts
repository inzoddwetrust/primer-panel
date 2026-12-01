// A server's connection by its passport (DM-241), as the API gives it: the
// server, waiting for its box or registered; the one command -- only in the
// answer that made its token (shown once); until when that command holds;
// the `install` the Panel queued for the box once it registered.

export interface Connection {
  server: { id: string; name: string; role: string }
  state: 'waiting' | 'registered'
  command: string | null
  expires_at: string | null
  registered_at: string | null
  install: string | null
}
