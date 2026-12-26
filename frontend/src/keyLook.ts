import { watch, type Ref } from 'vue'
import type { ApiClient } from './api/client'
import { apiPath } from './api/paths'
import { codeText } from './codes'
import type { KeyWait } from './run'

// DM-377: "Check the key" of a run that waits: `key-look` reaches it, it looks
// at once, and its answer comes as the wait changes. The command itself is
// asked after beside it: one the machine refused (the run waits for no key
// now) is said in the machine's words. The first of the two is the answer;
// none in LOOK_MS -- said so, the button free to be pressed again. Changed by
// DM-235: one press for the run's page and the card -- the run's page hears
// the wait by its stream, the card reads it again (`poll`) each ASK_MS while
// the press waits; both stop with the answer, or with the page left
// (`signal`).
export const LOOK_MS = 15000
export const ASK_MS = 1000

export interface Pressed {
  state: string
  refusal: string | null
  refusal_reason?: { refused?: string; params?: Record<string, unknown> } | null
}

// A refused or expired command in words: the machine's, else the Panel's.
export function refusedWords(
  command: Pressed,
  locale: string,
  t: (key: string) => string,
  te: (key: string) => boolean,
): string {
  const why = command.refusal_reason
  const words = why?.refused ? codeText(locale, 'refused/' + why.refused, why.params ?? {}) : null
  if (words) return words
  const own = `cmd.refused.${command.refusal}`
  return te(own) ? t(own) : t('key.unanswered')
}

export interface Look {
  api: ApiClient
  serverId: string
  runId: string
  // the wait as the page holds it: the answer is a change of it
  wait: Ref<KeyWait | null>
  // a refused or expired command in words
  refused: (command: Pressed) => string
  // no answer in LOOK_MS, in words
  unanswered: string
  // the card: the wait read again
  poll?: () => Promise<void>
  // the page left: the press stops waiting
  signal?: AbortSignal
}

// Whether the key works; words -- the press reached no wait, and why.
export async function lookAtKey(look: Look): Promise<boolean | string> {
  const before = look.wait.value
  let done: (ok: boolean | string) => void = () => {}
  const answered = new Promise<boolean | string>((resolve) => (done = resolve))
  let asked: ReturnType<typeof setTimeout> | undefined
  let settled = false
  const stop = watch(look.wait, (now) => {
    const same = now?.at === before?.at && now?.state === before?.state
    if (!same || now?.attempt?.attempt !== before?.attempt?.attempt)
      done(now?.attempt?.result === 'access' || now?.state === 'granted')
  })
  const late = setTimeout(() => done(look.unanswered), LOOK_MS)
  const left = (): void => done(false)
  look.signal?.addEventListener('abort', left)
  try {
    const made = await look.api.post<{ id: string }>(
      apiPath`/api/v1/servers/${look.serverId}/commands`,
      {
        verb: 'key-look',
        args: { run_id: look.runId },
        confirmed: true,
      },
    )
    const ask = async (): Promise<void> => {
      if (settled) return
      try {
        if (look.poll) await look.poll()
        const now = await look.api.get<Pressed>(
          apiPath`/api/v1/servers/${look.serverId}/commands/${made.id}`,
        )
        if (now.state === 'refused' || now.state === 'expired') done(look.refused(now))
      } catch {
        // the wait may still answer; none -- LOOK_MS says so
      }
      if (!settled) asked = setTimeout(() => void ask(), ASK_MS)
    }
    asked = setTimeout(() => void ask(), ASK_MS)
    return await answered
  } finally {
    settled = true
    stop()
    clearTimeout(late)
    clearTimeout(asked)
    look.signal?.removeEventListener('abort', left)
  }
}
