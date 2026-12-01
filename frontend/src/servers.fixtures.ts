// Servers and what the page knows of them, for the specs of the server's
// actions and components (DM-229, DM-238): every right, a product with two
// entries, a copy, the releases.

import type { Copy, Known, Releases } from './actions'
import type { FleetServer } from './fleet'
import type { Button } from './server'

export const NOW = new Date('2026-11-29T12:00:00Z')

export function button(verb: string, extra: Partial<Button> = {}): Button {
  return {
    verb,
    preset: {},
    schema: { type: 'object', properties: {} },
    positionals: [],
    sure: false,
    name: 'never',
    destructive_options: {},
    sure_below: null,
    ...extra,
  }
}
export const MACHINE = button('self-update', {
  schema: {
    type: 'object',
    properties: { tag: { type: 'string', enum: ['v0.1.11', 'v0.1.12', 'v0.1.13'] } },
  },
})
export const EVERY = [
  'doctor',
  'start',
  'stop',
  'restart',
  'install',
  'update',
  'deploy',
  'rollback',
  'reinstall',
  'destroy',
  'db',
  'backup',
  'seed',
  'gc',
  'ssl',
].map((verb) =>
  // the machine's marks of destruction, as the API gives them (DM-241)
  verb === 'reinstall' || verb === 'destroy'
    ? button(verb, { name: 'always' })
    : verb === 'db'
      ? button(verb, { name: 'when', destructive_options: { action: ['restore', 'reset'] } })
      : button(verb),
)

export function server(extra: Partial<FleetServer> = {}): FleetServer {
  return {
    id: 's1',
    name: 'alpha-test',
    role: 'test',
    project: { id: 'p', slug: 'alpha', name: 'Alpha', kind: 'product' },
    heartbeat_at: null,
    machine_version: '0.1.12',
    machine_release: '0.1.13',
    verdict: null,
    stacks: [
      {
        stack: 'shop',
        release: '97634c4e1f2a3b4c5d6e7f8091a2b3c4d5e6f708',
        services: [],
        entries: [
          {
            entry: 'shop',
            persistent: false,
            services: [{ service: 'app', state: 'running', health: 'healthy' }],
          },
          { entry: 'files', persistent: true, services: [] },
        ],
      },
    ],
    health: null,
    ssl: {
      mode: 'letsencrypt',
      expires: '2027-02-17T00:00:00Z',
      renews_from: '2027-01-18T00:00:00Z',
    },
    measured_at: null,
    reasons: [],
    resources: null,
    machine_update: null,
    ...extra,
  }
}

export const RELEASES: Releases = {
  root: 'shop',
  current: { release: 'v1.1.0', at: '2026-11-20T10:00:00Z', run_id: 'r1' },
  previous: { release: 'v1.0.0', at: '2026-11-10T10:00:00Z', run_id: 'r2' },
  deployed: ['v1.2.0', 'v1.1.0'],
}
export const COPY: Copy = {
  entry: 'shop',
  path: '/opt/pridem/backups/r3/shop.dump',
  bytes: 1048576,
  kind: 'manual',
  at: '2026-11-28T23:10:00Z',
  run_id: 'r3',
}

export function known(extra: Partial<Known> = {}): Known {
  return {
    server: server(),
    buttons: [...EVERY, MACHINE],
    releases: RELEASES,
    copies: [COPY],
    branch: 'dev',
    behind: null,
    profiles: null,
    renewFailed: null,
    when: (moment) => `<${moment}>`,
    size: (bytes) => `${bytes} B`,
    now: NOW,
    ...extra,
  }
}
