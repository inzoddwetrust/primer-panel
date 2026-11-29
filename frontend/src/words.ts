// The one dictionary of the page (DM-221): every internal name the API gives
// -> the key of its word in texts/<language>.json (`w.*`). A person reads no
// internal code: a code shows only under "Technical details". The tests hold
// these tables written out.

// The verbs of the machine, as a button (`w.verb.<verb>.do`) and as a line of
// the history (`w.verb.<verb>.done`). An unknown verb shows its own name.
export const VERBS = [
  'deploy',
  'rollback',
  'restart',
  'start',
  'stop',
  'install',
  'update',
  'verb',
  'doctor',
  'status',
  'self-update',
  'ssl',
  'gc',
  'backup',
  'db',
  'seed',
  'reinstall',
  'destroy',
  'register',
  'check',
  'version',
  'state',
  'report',
  'logs',
] as const

// The four groups of the canvas. The machine's groups (server, deploy, data,
// host, logs, project) are told into them by verb; "danger" is the buttons a
// box always confirms by name (`name: 'always'`) -- reinstall, destroy.
export type Group = 'product' | 'server' | 'data' | 'danger'
export const GROUPS: readonly Group[] = ['product', 'server', 'data', 'danger']

// Each button's group, and whether it is first-hand (on the canvas) or under
// "More" of its group.
export const PLACE: Record<string, { group: Group; more: boolean }> = {
  deploy: { group: 'product', more: false },
  rollback: { group: 'product', more: false },
  restart: { group: 'product', more: false },
  install: { group: 'product', more: true },
  update: { group: 'product', more: true },
  start: { group: 'product', more: true },
  stop: { group: 'product', more: true },
  verb: { group: 'product', more: true },
  doctor: { group: 'server', more: false },
  'self-update': { group: 'server', more: false },
  ssl: { group: 'server', more: false },
  gc: { group: 'server', more: false },
  status: { group: 'server', more: true },
  backup: { group: 'data', more: false },
  db: { group: 'data', more: false },
  seed: { group: 'data', more: true },
  reinstall: { group: 'danger', more: false },
  destroy: { group: 'danger', more: false },
}

export function groupOf(verb: string, alwaysByName: boolean): { group: Group; more: boolean } {
  if (alwaysByName) return { group: 'danger', more: false }
  return PLACE[verb] ?? { group: 'server', more: true }
}

export function isKnownVerb(verb: string): boolean {
  return (VERBS as readonly string[]).includes(verb)
}

// The steps of the machine v0.1.13 with a phrase (`w.step.<name>`); another
// step reads `w.step_unknown`, its name under the technical details.
export const STEPS = [
  'age_key',
  'agent_restart',
  'agent_service',
  'backup_scope',
  'box_key',
  'build',
  'check_lock',
  'daemon_json',
  'data_copy',
  'db_dump',
  'db_migrate',
  'db_reset',
  'db_restore',
  'db_swap',
  'deploy_key',
  'derive_env',
  'egress',
  'ensure_network',
  'fetch_packages',
  'fetch_passport',
  'fetch_root',
  'fetch_services',
  'final_check',
  'finalize',
  'forget_state',
  'frontend',
  'gc',
  'leftover',
  'locale',
  'memory',
  'migrate',
  'nginx',
  'ops_key',
  'packages',
  'pair_networks',
  'password_login',
  'preflight',
  'project_verb',
  'provision_host',
  'register',
  'release',
  'remove_files',
  'remove_objects',
  'remove_timers',
  'render_env',
  'restore_timers',
  'schema',
  'seams_check',
  'seams_verify',
  'seed',
  'seed_reset',
  'seeds',
  'service_restart',
  'service_start',
  'service_stop',
  'ssl',
  'ssl_renew',
  'start_restored',
  'start_stopped',
  'stop_for_migrate',
  'stop_for_restore',
  'swap',
  'switch',
  'tests',
  'timers',
  'tls_files',
  'types',
  'up',
  'wait_host_quiet',
  'write_key',
] as const

export function stepKey(name: string): string {
  return (STEPS as readonly string[]).includes(name) ? `w.step.${name}` : 'w.step_unknown'
}

export const ROLES = ['test', 'prod', 'preview'] as const
export const RESULTS = ['green', 'red', 'incomplete'] as const
export const REASONS = [
  'no-heartbeat',
  'verdict-unverified',
  'verdict-red',
  'service-unhealthy',
  'machine-behind',
  'ssl-due',
] as const

// The look of a result: the ring of the canvas (ok / half / bad).
export function ringOf(result: string | null | undefined): 'ok' | 'half' | 'bad' | 'run' {
  if (result === 'green') return 'ok'
  if (result === 'incomplete') return 'half'
  if (result === 'red') return 'bad'
  return 'run'
}

// A size in bytes as the canvas writes it: "13 ГБ", "1,6 ГБ".
export function gigabytes(bytes: number, locale: string): string {
  const value = bytes / 1024 ** 3
  const digits = value >= 10 ? 0 : 1
  return new Intl.NumberFormat(locale, {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  }).format(value)
}

// The permissions of a project in the canvas' order (`w.perm.<p>.title`,
// `.hint`, `.short` -- the box of a right, the head of a column).
export const PERMISSIONS = [
  'deploy_test',
  'deploy_prod',
  'seeds',
  'db',
  'passport',
  'servers',
  'project_verbs',
  'people',
  'destructive',
] as const

export function byCanvas(permissions: readonly string[]): string[] {
  const order = PERMISSIONS as readonly string[]
  const at = (p: string) => (order.includes(p) ? order.indexOf(p) : order.length)
  return [...permissions].sort((a, b) => at(a) - at(b))
}
