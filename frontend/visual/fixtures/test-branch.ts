import type { World } from '../answers'
import {
  before,
  declared,
  field,
  head,
  passport,
  run,
  seenAll,
  slot,
  stack,
  tag,
  up,
  verb,
  verbs,
  world,
} from './build'

// A test server on a branch: the product runs a commit of `develop`, the
// box's mirror holds a newer one; a newer version is out for the product and
// for one part -- the tiles and both Update windows have their rows.
const HEAD = '5d0c3b1a9f8e7d6c5b4a39281706f5e4d3c2b1a0'
export function testBranch(): World {
  const server = head({
    name: 'birch',
    role: 'test',
    machine: '0.1.30',
    stacks: [
      stack({
        stack: 'orbit',
        release: '97634c4e1f2a3b4c5d6e7f8091a2b3c4d5e6f708',
        containers: up('app', 'frontend', 'postgres'),
      }),
      stack({ stack: 'relay', release: 'v4.6.0', containers: up('relay-app', 'relay-postgres') }),
      stack({ stack: 'ledger', release: 'v0.9.0', containers: up('app', 'postgres') }),
    ],
    product: {
      stack: 'orbit',
      release: '97634c4e1f2a3b4c5d6e7f8091a2b3c4d5e6f708',
      ref: 'develop',
      kind: 'branch',
      remote: {
        head: { commit: HEAD, committed_at: before(50) },
        tags: [tag('v1.0.8', 1), tag('v1.0.7', 3)],
      },
    },
    services: [
      { stack: 'relay', release: 'v4.6.0', locked: 'v4.6.0', tried: false, newest: '4.6.0' },
      { stack: 'ledger', release: 'v0.9.0', locked: 'v0.9.0', tried: false, newest: '0.9.1' },
    ],
    brand: [slot('skin', 'birch-pack', 'ceaf4120aa11bb22cc33dd44ee55ff6677889900')],
  })
  return world({
    server,
    seen: seenAll(server),
    verbs: verbs(['v0.1.30']),
    passport: passport(
      [
        field('server.name', 'birch'),
        field('server.role', 'test'),
        field('product.ref', 'develop'),
        field('packages.skin.ref', 'main'),
      ],
      [],
    ),
    declared: declared('develop', [verb('orbit', 'count-rows')]),
    declaredOf: {
      'v1.0.8': declared(
        'v1.0.8',
        [],
        [
          { stack: 'relay', locked: '4.7.0', installed: '4.6.0' },
          { stack: 'ledger', locked: '0.9.0', installed: '0.9.0' },
        ],
      ),
      develop: declared('develop', [], []),
    },
    tags: { tags: ['v1.0.8', 'v1.0.7'], live: true, said: null },
    runs: [run({ minutes: 200, verb: 'update', took: 6, args: { ref: 'develop' } })],
    auto: {
      token: 'au_77aa11bb22cc33dd',
      branch: 'develop',
      daily_at: '06:00',
      address: 'https://api.panel.test/api/v1/auto-update/birch',
      last: { state: 'done', reason: null, commit: '97634c4e1f2a3b4c', run_url: null },
    },
  })
}
