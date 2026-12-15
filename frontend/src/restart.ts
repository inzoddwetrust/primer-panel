import { ApiError, ApiNetworkError } from './api/client'

// DM-317: the Panel's own server is a server of the Panel -- its update
// restarts the Panel in the middle of the run. Meanwhile the API is not there:
// nginx answers 502 or 504 (503 while the app starts), or nothing answers. A
// page that waits on a run or a command says so and goes on asking.
const AWAY = new Set([502, 503, 504])

export function unanswered(failure: unknown): boolean {
  if (failure instanceof ApiNetworkError) return true
  return failure instanceof ApiError && AWAY.has(failure.status)
}
