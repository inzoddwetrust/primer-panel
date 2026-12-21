// A line of a server's history (DM-238, the live check 29.11): its title is
// an action with what it acted on ("Копия базы X", "Обновление бренда"), not
// the machine's verb; under it, the outcome in words by the facts of its
// verdict (src/outcome.ts). What the verdict's arguments do not name, the
// verb's own word says.

import type { Text } from './actions'

// the passport's section of the packages: their name on every page
export const PACKAGES = 'packages'

type Args = Record<string, unknown> | null | undefined

function str(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null
}

// The title of a run, as a key of the texts; null -- the verb's own word.
export function historyTitle(verb: string | null, args: Args): Text | null {
  if (verb === null || !args) return null
  if (verb === 'update') {
    const component = str(args['component'])
    if (component === null) return null
    // the packages are named as the passport names their section, like the
    // other parts by their stacks -- no word of the Panel's for them
    if (component === 'brand') return { key: 'hist.update_component', params: { name: PACKAGES } }
    const [name, version] = component.split('=')
    return version
      ? { key: 'hist.update_component_version', params: { name: name ?? '', version } }
      : { key: 'hist.update_component', params: { name: component } }
  }
  if (verb === 'deploy' && str(args['ref']))
    return { key: 'hist.deploy', params: { ref: str(args['ref']) ?? '' } }
  if (verb === 'self-update' && str(args['tag'])) {
    return { key: 'hist.self_update', params: { tag: (str(args['tag']) ?? '').replace(/^v/, '') } }
  }
  if (verb === 'db dump' && str(args['stack']))
    return { key: 'hist.db_dump', params: { stack: str(args['stack']) ?? '' } }
  if (verb === 'db restore' && str(args['stack'])) {
    return { key: 'hist.db_restore', params: { stack: str(args['stack']) ?? '' } }
  }
  if (verb === 'restart' || verb === 'stop' || verb === 'start') {
    const name = str(args['service']) ?? str(args['stack'])
    return name === null ? null : { key: `hist.${verb}`, params: { name } }
  }
  return null
}
