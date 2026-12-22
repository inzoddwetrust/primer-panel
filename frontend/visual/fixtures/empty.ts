import type { World } from '../answers'
import { declared, field, head, passport, stack, verbs, world } from './build'

// The empty set: a product alone -- one container, no services, no packages,
// no commands, no warnings, no history, no backups, no auto-update.
export function empty(): World {
  return world({
    server: head({
      name: 'solo',
      role: 'prod',
      machine: '0.1.30',
      stacks: [stack({ stack: 'kiln', release: 'v0.3.0', containers: [{ service: 'app' }] })],
      product: {
        stack: 'kiln',
        release: 'v0.3.0',
        ref: 'v0.3.0',
        kind: 'tag',
        remote: { tags: [] },
      },
      services: [],
      brand: [],
    }),
    declared: declared('v0.3.0', []),
    verbs: verbs(['v0.1.30'], ['doctor']),
    passport: passport(
      [field('server.name', 'solo'), field('server.role', 'prod'), field('product.ref', 'v0.3.0')],
      [],
    ),
  })
}
