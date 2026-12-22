import type { Json, World } from '../answers'
import {
  before,
  declared,
  field,
  head,
  passport,
  run,
  secret,
  seenAll,
  slot,
  stack,
  tag,
  up,
  verb,
  verbs,
  world,
} from './build'

// The big set: a product and seven services under long names, with and
// without dashes; dozens of keys with long values; five warnings over four
// stacks; many product commands; a long history. Nothing may overflow.
const PRODUCT = 'observatory-of-everything-and-then-some-more'
const SERVICES = [
  'notifications-and-outgoing-messages-dispatcher',
  'billingandinvoicingandreconciliationservice',
  'search',
  'media-transcoding-and-thumbnail-generation-workers',
  'identity',
  'reportingandanalyticsandexportsaggregationpipeline',
  'scheduler-of-recurring-and-one-off-background-jobs',
]
const WARNINGS: Record<string, string[]> = {
  [PRODUCT]: [
    'The storage bucket "primary-eu-central-with-a-very-long-name-indeed" answers slowly: 4 of the last 10 checks took over 5 seconds.',
  ],
  [SERVICES[0] as string]: [
    'Sender "noreply@a-rather-long-subdomain.mail.example" is not verified and its letters are dropped.',
    'Connection key "north-1" is not in this instance\'s profile and is ignored. Remove it from the secrets.',
  ],
  [SERVICES[1] as string]: ['The exchange rates are 3 days old: the provider did not answer.'],
  [SERVICES[4] as string]: [
    'Averyveryverylongwordwithoutanyspacesatallthatmuststillwrapinsidethestripandnotoverflowthepage.',
  ],
}

export function big(): World {
  const stacks = [
    stack({
      stack: PRODUCT,
      release: 'v12.104.7',
      containers: up(
        'app',
        'frontend',
        'postgres',
        'redis',
        'a-container-with-a-really-long-service-name-01',
        'storage',
        'worker',
      ),
      warnings: WARNINGS[PRODUCT],
    }),
    ...SERVICES.map((name, at) =>
      stack({
        stack: name,
        release: `v${at + 1}.${at * 7}.${at}`,
        containers:
          at === 2
            ? [
                { service: 'app', state: 'restarting', health: 'unhealthy' },
                { service: 'index', state: 'exited', health: 'none' },
              ]
            : up(
                ...Array.from(
                  { length: (at % 4) + 2 },
                  (_, i) => `${name.slice(0, 12)}-part-${i + 1}`,
                ),
              ),
        warnings: WARNINGS[name] ?? [],
      }),
    ),
  ]
  const server = head({
    name: 'a-server-with-a-long-name-for-the-big-set-01',
    role: 'test',
    machine: '0.1.29',
    stacks,
    product: {
      stack: PRODUCT,
      release: 'v12.104.7',
      ref: 'feature/a-long-branch-name-with-many-words-in-it',
      kind: 'branch',
      instance: 'north-european-instance',
      remote: { tags: [tag('v12.105.0', 1), tag('v12.104.7', 9)] },
    },
    services: SERVICES.map((name, at) => ({
      stack: name,
      release: `v${at + 1}.${at * 7}.${at}`,
      locked: `v${at + 1}.${at * 7}.${at}`,
      tried: false,
      newest: at % 3 === 0 ? `${at + 1}.${at * 7}.${at + 1}` : `${at + 1}.${at * 7}.${at}`,
    })),
    brand: ['skin', 'texts', 'emails', 'legal-documents-and-policies', 'billing-config'].map(
      (name, at) => slot(name, 'a-pack-of-packages', `${at}eaf4120aa11bb22cc33dd44ee55ff667788990`),
    ),
    extra: { reasons: ['service-unhealthy'] },
  })
  const fields: Json[] = [
    field('server.name', 'a-server-with-a-long-name-for-the-big-set-01'),
    field('server.role', 'test'),
    field('languages', ['en', 'de', 'fr', 'es', 'it', 'pl', 'uk', 'ru', 'pt', 'nl', 'sv', 'fi']),
    field(
      'options',
      Array.from({ length: 14 }, (_, i) => `option-number-${i + 1}`),
    ),
    field('product.ref', 'feature/a-long-branch-name-with-many-words-in-it'),
    ...Array.from({ length: 8 }, (_, i) =>
      field(`domains.site-${i + 1}`, `site-${i + 1}.a-rather-long-subdomain.example`),
    ),
    ...Array.from({ length: 12 }, (_, i) =>
      field(
        `params.${PRODUCT}.A_PARAMETER_WITH_A_LONG_NAME_NUMBER_${i + 1}`,
        i % 3 === 0 ? 'x'.repeat(140) : `value ${i + 1}`,
      ),
    ),
    ...SERVICES.flatMap((name) => [
      field(
        `params.${name}.ENDPOINT_URL`,
        `https://${name}.internal.example/api/v2/endpoint?with=a&long=query&string=indeed`,
      ),
      field(`params.${name}.TIMEOUT_SECONDS`, 30),
    ]),
  ]
  const secrets = [
    ...Array.from({ length: 5 }, (_, i) =>
      secret(PRODUCT, `A_SECRET_WITH_A_LONG_NAME_${i + 1}`, 'S'.repeat(96)),
    ),
    ...SERVICES.map((name) => secret(name, 'API_TOKEN', null)),
  ]
  return world({
    server,
    seen: seenAll(server),
    verbs: verbs(['v0.1.29', 'v0.1.30']),
    passport: passport(fields, secrets, 207, 207),
    declared: declared(
      'v12.104.7',
      Array.from({ length: 18 }, (_, i) =>
        verb(
          i % 2 ? PRODUCT : (SERVICES[i % 7] as string),
          `a-command-with-a-long-name-number-${i + 1}`,
          [],
          i % 5 === 0,
        ),
      ),
    ),
    tags: { tags: ['v12.105.0', 'v12.104.7'], live: true, said: null },
    runs: Array.from({ length: 14 }, (_, i) =>
      run({
        minutes: 30 + i * 400,
        verb: ['update', 'backup', 'doctor', 'restart', 'gc'][i % 5] as string,
        by: i % 2 ? 'timer' : 'you',
        result: i % 6 === 5 ? 'red' : 'green',
        args: i % 5 === 3 ? { stack: SERVICES[i % 7] as string } : {},
      }),
    ),
    auto: {
      token: 'au_3f9c1d7b2a6e4c8f',
      branch: 'feature/a-long-branch-name-with-many-words-in-it',
      daily_at: null,
      address: 'https://api.panel.test/api/v1/auto-update/a-server-with-a-long-name',
      last: {
        state: 'failed',
        reason: {
          code: 'x',
          step: 'build',
          words: 'The build of the newest commit failed: the tests did not pass.',
        },
        commit: null,
        run_url: null,
      },
    },
    backups: {
      store: true,
      own: Array.from({ length: 5 }, (_, i) => ({
        id: `b${i}`,
        made_at: before(300 + i * 1440),
        bytes: 9.4e9,
        databases: 8,
        volumes: 3,
        server: null,
        place: 'store',
      })),
      others: [],
    },
  })
}
