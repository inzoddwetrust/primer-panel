<script setup lang="ts">
// "Что установлено" (DM-238, board "Сервер — тестовый"): the server's
// components -- the machine with its parts (their state alone), the brand,
// the product, its services -- each a line with its version, its state and
// its own update (src/components.ts); under the product and each service,
// every container, always in sight, with ↻ ■ ▶ by its state -- and, changed
// by DM-312, ≡ its last lines; ✓ the product's tests on a test server. A machine that
// does not say its components: the stacks as the box measured them, every
// container in sight too.
import { computed } from 'vue'
import ComponentCard from './ComponentCard.vue'
import StackWarnings from './StackWarnings.vue'
import { useI18n } from 'vue-i18n'
import {
  can,
  containerActs,
  containerOf,
  entryActs,
  logsAct,
  shortRelease,
  testAct,
  type Act,
  type Entry,
  type Known,
  type Service,
  type Stack,
  type Text,
} from '../actions'
import {
  behindHead,
  brandAct,
  machineAct,
  newerMachines,
  partsOf,
  partWell,
  productOf,
  releaseOf,
  servicesOf,
  stacksOf,
  PASSPORT,
  type Brand,
} from '../components'
import { awaitingFresh, measured, warnedOf, type MachinePart } from '../fleet'
import { ago, dayAndTime } from '../when'

// DM-246, the board "Установка": during the first installation the machine's
// parts are not shown -- they are coming up, not broken
// changed by DM-328: a card a component (Server, each stack, the brand), the
// keys of the passport, the commands and the search of each in its body --
// given by the page (`#card`); `extra` -- the stacks of the passport no
// component names (not installed on the box).
const props = defineProps<{ known: Known; noParts?: boolean; extra?: string[] }>()
// DM-312: a search in a container's log, where the API gives `logs-find`
const searchable = computed(() => can(props.known, 'logs-find'))
const emit = defineEmits<{ open: [act: Act]; search: [container: string] }>()
const { t, te, locale } = useI18n()

const ICON: Record<string, string> = {
  'self-update': '↑',
  [PASSPORT]: '↑',
  update: '↑',
  deploy: '↑',
  restart: '↻',
  stop: '■',
  start: '▶',
  // DM-312: the last lines of a container; the product's tests
  'logs-tail': '≡',
  test: '✓',
}

function say(text: Text): string {
  return t(text.key, text.params ?? {})
}

function when(moment: string): string {
  return dayAndTime(moment, t, locale.value, new Date(), true)
}

const components = computed(() => props.known.server.components ?? null)
// changed by DM-323 (one truth): the heartbeat's version first -- it comes
// every minute; the components are the box's last full measure
const machineVersion = computed(
  () => props.known.server.machine_version ?? components.value?.machine.version ?? null,
)
// DM-323: a run that changes what runs ended after the box's last measure --
// the machine's row (self-update) or the others' say "updating", not the
// versions measured before it
const stale = computed(() => props.known.server.stale ?? null)
const machineStale = computed(() => stale.value?.verb === 'self-update')
const restStale = computed(() => stale.value !== null && stale.value.verb !== 'self-update')
const newest = computed(() => newerMachines(props.known)[0] ?? null)
const parts = computed(() => (props.noParts ? null : partsOf(props.known)))
const machine = computed(() => machineAct(props.known))

const brand = computed((): Brand[] => components.value?.brand ?? [])
const brandUpdate = computed(() => brandAct(props.known))
const brandBranch = computed(() => brand.value.find((b) => b.kind === 'branch')?.ref ?? null)
const brandBehind = computed(() =>
  brand.value.some((b) => behindHead(releaseOf(b.release), b.remote)),
)

const product = computed(() => productOf(props.known))
const productBehind = computed(() =>
  product.value === null
    ? false
    : behindHead(releaseOf(product.value.release), product.value.remote),
)
const services = computed(() => servicesOf(props.known))
const productName = computed(() => product.value?.stack ?? '')
const test = computed(() => props.known.server.role !== 'prod')

function partName(part: MachinePart): string {
  const key = `comp.part.${part.part.replace(':', '_')}`
  return te(key) ? t(key) : part.part
}

function partState(part: MachinePart): string {
  const timer = part.part.startsWith('timer:')
  const key = timer ? `comp.timer_state.${part.state}` : `comp.state.${part.state}`
  const word = te(key) ? t(key) : part.state
  if (part.part === 'agent' && props.known.server.heartbeat_at) {
    return `${word} · ${t('comp.machine.heard', { ago: ago(props.known.server.heartbeat_at, t) })}`
  }
  return part.next_at ? `${word} · ${t('comp.machine.next', { at: when(part.next_at) })}` : word
}

const machineRing = computed(() => {
  if (parts.value === null) return 'half'
  return parts.value.every(partWell) ? 'ok' : 'bad'
})

const partsLine = computed(() => {
  const found = parts.value
  if (found === null) return null
  const ill = found.filter((p) => !partWell(p)).length
  const count = t('comp.machine.parts', { n: found.length })
  return ill === 0
    ? `${count} · ${t('server.healthy')}`
    : `${count} · ${t('comp.machine.ill', { n: ill })}`
})

function slotDate(slot: Brand): string | null {
  const release = releaseOf(slot.release)
  if (!measured(slot.remote) || !slot.remote.head || release === null) return null
  return slot.remote.head.commit.startsWith(release) ? when(slot.remote.head.committed_at) : null
}

function containersLine(stacks: Stack[]): string {
  const all = stacks.flatMap((s) => s.services ?? [])
  if (stacks.some((s) => s.services === null)) return t('fleet.no_data')
  const ill = all.filter((s) => s.health === 'unhealthy').length
  const count = t('server.containers', { n: all.length })
  return ill === 0
    ? `${count} · ${t('server.healthy')}`
    : `${count} · ${t('server.ill', { n: ill })}`
}

function ring(stacks: Stack[]): string {
  if (stacks.length === 0 || stacks.some((s) => s.services === null)) return 'half'
  return stacks.some((s) => (s.services ?? []).some((c) => c.health === 'unhealthy')) ? 'bad' : 'ok'
}

function entries(stacks: Stack[]): Entry[] {
  return stacks.flatMap((s) => s.entries ?? [])
}

// The buttons of a component's own stack: ↻ ■ (or ▶) of its one entry.
function stackActs(stacks: Stack[]): Act[] {
  const all = entries(stacks)
  return all.length === 1 ? entryActs(props.known, all[0] as Entry) : []
}

function serviceRing(service: Service): string {
  if (service.health === 'unhealthy' || service.state === 'dead') return 'bad'
  return service.state === 'running' ? 'ok' : 'half'
}

function serviceState(service: Service): string {
  const word = te(`ctr.state.${service.state}`) ? t(`ctr.state.${service.state}`) : service.state
  if (service.health === 'unhealthy') return `${word} · ${t('ctr.unhealthy')}`
  if (service.health === 'starting') return `${word} · ${t('ctr.starting')}`
  return word
}

// A container of a one-shot job (changed by DM-241: the machine names the
// job's service): no "Start" -- it is no long-running service -- and when
// the job last ended well.
function jobOf(entry: Entry, service: Service) {
  return (entry.jobs ?? []).find((job) => job.service === service.service) ?? null
}

function jobState(entry: Entry, service: Service): string | null {
  const job = jobOf(entry, service)
  if (job === null) return null
  return job.last ? t('comp.job.done', { at: when(job.last.at) }) : t('comp.job.never')
}

function acts(entry: Entry, service: Service): Act[] {
  const found = jobOf(entry, service) === null ? containerActs(props.known, entry, service) : []
  // DM-312: "Logs" of every container, a job's too
  const logs = logsAct(props.known, entry, service)
  return logs ? [...found, logs] : found
}

const productButtons = computed((): Act[] => {
  // changed by DM-344: the product's Update is its card's (the mock-up) --
  // here what runs inside it. DM-312: "Run tests" at the product, where the
  // API gives it (a test server)
  const tests = testAct(props.known)
  return [...(tests ? [tests] : []), ...stackActs(stacksOf(props.known, 'product'))]
})

function serviceButtons(service: (typeof services.value)[number]): Act[] {
  // changed by DM-344: a part's Update is its tile's (the mock-up)
  return stackActs(stacksOf(props.known, service.stack))
}

function title(act: Act, service?: string): string {
  if (act.off) return say(act.off)
  if (service !== undefined && act.verb === 'update') {
    return t('comp.service.update_title', { name: service })
  }
  // changed by DM-310: the product's update goes through the passport
  if (act.verb === PASSPORT) {
    return props.known.server.role === 'prod'
      ? t('comp.product.deploy_hint', { name: productName.value })
      : t('comp.product.update_title', { name: productName.value })
  }
  return say(act.label)
}

// DM-328: the containers of a stack, as the search in the logs names them
function containersOf(component: 'product' | string): string[] {
  return entries(stacksOf(props.known, component)).flatMap((entry) =>
    (entry.services ?? []).map((service) => containerOf(entry.entry, service.service)),
  )
}
const serverId = computed(() => props.known.server.id)

function serviceRelease(release: string | { unmeasured: string }): string {
  return shortRelease(releaseOf(release)) ?? t('fleet.no_data')
}
</script>

<template>
  <section class="box" data-test="installed">
    <h2>{{ t('server.stands') }}</h2>

    <ComponentCard :server-id="serverId" card="server" test-id="comp-machine">
      <template #line>
        <div class="row head-row">
          <span class="st" :class="machineRing"></span>
          <span class="n">{{ t('comp.machine.name') }}</span>
          <span v-if="machineStale" class="mu" data-test="updating">{{ t('comp.updating') }}</span>
          <!-- changed by DM-344: the machine's fact of the page's head, here -->
          <span v-else-if="awaitingFresh(known.server)" class="mu" data-test="awaiting-fresh">{{
            t('fleet.awaiting_fresh')
          }}</span>
          <span v-else class="mono mu">{{ machineVersion ?? t('fleet.no_data') }}</span>
          <span class="m" data-test="machine-line"
            >{{
              newest === null ? t('comp.machine.latest') : t('comp.machine.newer', { tag: newest })
            }}<template v-if="partsLine"> · {{ partsLine }}</template></span
          >
          <span v-if="machine" class="r icons">
            <button
              type="button"
              class="btn ico"
              :class="{ main: machine.off === null }"
              :disabled="machine.off !== null"
              :title="machine.off ? say(machine.off) : t('comp.machine.update_title')"
              :aria-label="machine.off ? say(machine.off) : t('comp.machine.update_title')"
              data-test="button-update-machine"
              @click="emit('open', machine)"
            >
              {{ ICON['self-update'] }}
            </button>
          </span>
        </div>
      </template>
      <div v-if="parts" class="ctrs">
        <div v-for="part in parts" :key="part.part" class="ctr" :data-test="`part-${part.part}`">
          <span class="cdot" :class="partWell(part) ? 'ok' : 'bad'"></span>
          <span class="n">{{ partName(part) }}</span>
          <span class="m">{{ partState(part) }}</span>
        </div>
        <p class="hint">{{ t('comp.machine.note') }}</p>
      </div>
      <slot name="card" card="server" :containers="[]" />
    </ComponentCard>

    <ComponentCard v-if="brand.length" :server-id="serverId" card="brand" test-id="comp-brand">
      <template #line>
        <div class="row head-row">
          <span class="st ok"></span>
          <span class="n"
            >{{ t('comp.brand.name')
            }}<template v-if="product?.instance">{{ ' ' }}{{ product.instance }}</template></span
          >
          <span v-if="restStale" class="mu" data-test="updating">{{ t('comp.updating') }}</span>
          <span v-else class="mono mu">{{ shortRelease(releaseOf(brand[0]!.release)) ?? '' }}</span>
          <span class="m"
            ><template v-if="brandBranch">{{
              t('comp.brand.branch', { branch: brandBranch })
            }}</template
            ><template v-if="brandBehind"> · {{ t('comp.brand.behind') }}</template
            ><!-- changed by DM-310: "latest version" / "no data" when nothing to take -->
            <span v-if="brandUpdate?.off" data-test="brand-off">
              · {{ say(brandUpdate.off) }}</span
            ></span
          >
          <span v-if="brandUpdate" class="r">
            <button
              type="button"
              class="btn"
              :class="{ main: brandUpdate.off === null }"
              :disabled="brandUpdate.off !== null"
              :title="brandUpdate.off ? say(brandUpdate.off) : t('apply.title')"
              data-test="button-update-brand"
              @click="emit('open', brandUpdate)"
            >
              {{ ICON['update'] }} {{ t('comp.update') }}
            </button>
          </span>
        </div>
      </template>
      <div class="ctrs">
        <div v-for="slot in brand" :key="slot.slot" class="ctr" :data-test="`slot-${slot.slot}`">
          <span class="cdot ok"></span>
          <span class="n">{{ slot.slot }}</span>
          <span class="m mono">{{
            shortRelease(releaseOf(slot.release)) ?? t('fleet.no_data')
          }}</span>
          <span v-if="slotDate(slot)" class="m">· {{ slotDate(slot) }}</span>
        </div>
        <p class="hint">{{ test ? t('comp.brand.note_test') : t('comp.brand.note_prod') }}</p>
      </div>
      <slot name="card" card="brand" :containers="[]" />
    </ComponentCard>

    <template v-if="components">
      <ComponentCard
        v-if="product"
        :server-id="serverId"
        :card="product.stack"
        :test-id="`comp-${product.stack}`"
        :warned="warnedOf(known.server, product.stack)"
      >
        <template #line>
          <div class="row head-row">
            <span class="st" :class="ring(stacksOf(known, 'product'))"></span>
            <span class="n">{{ product.stack }}</span>
            <span v-if="restStale" class="mu" data-test="updating">{{ t('comp.updating') }}</span>
            <span v-else class="mono mu">{{ shortRelease(releaseOf(product.release)) ?? '' }}</span>
            <!-- DM-252: a product pinned by a commit says so -->
            <span v-if="product.kind === 'commit'" class="mu" data-test="product-commit">{{
              t('comp.product.kind_commit', { commit: product.ref.slice(0, 7) })
            }}</span>
            <span class="m"
              >{{ containersLine(stacksOf(known, 'product'))
              }}<template v-if="productBehind && test">
                · {{ t('comp.product.behind_short') }}</template
              ></span
            >
            <span class="r icons">
              <button
                v-for="act in productButtons"
                :key="act.id"
                type="button"
                class="btn ico"
                :disabled="act.off !== null"
                :title="title(act)"
                :aria-label="title(act)"
                :data-test="`button-${act.id}`"
                @click="emit('open', act)"
              >
                {{ ICON[act.verb] }}
              </button>
            </span>
          </div>
        </template>
        <div class="ctrs">
          <template v-for="entry in entries(stacksOf(known, 'product'))" :key="entry.entry">
            <div
              v-if="entries(stacksOf(known, 'product')).length > 1"
              class="ctr entry-row"
              :data-test="`entry-${entry.entry}`"
            >
              <span class="n">{{ entry.entry }}</span>
              <span class="r icons">
                <button
                  v-for="act in entryActs(known, entry)"
                  :key="act.id"
                  type="button"
                  class="btn ico"
                  :title="say(act.label)"
                  :aria-label="say(act.label)"
                  :data-test="`button-${act.id}`"
                  @click="emit('open', act)"
                >
                  {{ ICON[act.verb] }}
                </button>
              </span>
            </div>
            <p v-if="entry.services === null" class="ctr mu">{{ t('ctr.no_data') }}</p>
            <div
              v-for="service in entry.services ?? []"
              :key="[entry.entry, service.service].join(' ')"
              class="ctr"
              :data-test="`container-${entry.entry}-${service.service}`"
            >
              <span class="cdot" :class="serviceRing(service)"></span>
              <span class="n mono">{{ service.service }}</span>
              <span class="m">{{ jobState(entry, service) ?? serviceState(service) }}</span>
              <span class="r icons">
                <button
                  v-for="act in acts(entry, service)"
                  :key="act.id"
                  type="button"
                  class="btn ico"
                  :title="say(act.label)"
                  :aria-label="say(act.label)"
                  :data-test="`button-${act.id}`"
                  @click="emit('open', act)"
                >
                  {{ ICON[act.verb] }}
                </button>
                <!-- DM-312: a search in this container's log -->
                <button
                  v-if="searchable"
                  type="button"
                  class="btn ico"
                  :title="t('comp.search')"
                  :aria-label="t('comp.search')"
                  :data-test="`search-${entry.entry}-${service.service}`"
                  @click="emit('search', containerOf(entry.entry, service.service))"
                >
                  ⌕
                </button>
              </span>
            </div>
          </template>
        </div>
        <slot name="card" :card="product.stack" :containers="containersOf('product')" />
      </ComponentCard>

      <ComponentCard
        v-for="service in services"
        :key="service.stack"
        :server-id="serverId"
        :card="service.stack"
        :test-id="`comp-${service.stack}`"
        :warned="warnedOf(known.server, service.stack)"
      >
        <template #line>
          <div class="row head-row">
            <span class="st" :class="ring(stacksOf(known, service.stack))"></span>
            <span class="n">{{ service.stack }}</span>
            <span v-if="restStale" class="mu" data-test="updating">{{ t('comp.updating') }}</span>
            <span v-else class="mono mu">{{ serviceRelease(service.release) }}</span>
            <span class="m"
              >{{ containersLine(stacksOf(known, service.stack))
              }}<template v-if="service.tried">
                ·
                {{
                  t(service.by_passport ? 'comp.service.by_passport' : 'comp.service.tried', {
                    locked: serviceRelease(service.locked),
                  })
                }}</template
              ></span
            >
            <span class="r icons">
              <button
                v-for="act in serviceButtons(service)"
                :key="act.id"
                type="button"
                class="btn ico"
                :title="title(act, service.stack)"
                :aria-label="title(act, service.stack)"
                :data-test="`button-${act.id}`"
                @click="emit('open', act)"
              >
                {{ ICON[act.verb] }}
              </button>
            </span>
          </div>
        </template>
        <div class="ctrs">
          <template v-for="entry in entries(stacksOf(known, service.stack))" :key="entry.entry">
            <p v-if="entry.services === null" class="ctr mu">{{ t('ctr.no_data') }}</p>
            <div
              v-for="container in entry.services ?? []"
              :key="[entry.entry, container.service].join(' ')"
              class="ctr"
              :data-test="`container-${entry.entry}-${container.service}`"
            >
              <span class="cdot" :class="serviceRing(container)"></span>
              <span class="n mono">{{ container.service }}</span>
              <span class="m">{{ jobState(entry, container) ?? serviceState(container) }}</span>
              <span class="r icons">
                <button
                  v-for="act in acts(entry, container)"
                  :key="act.id"
                  type="button"
                  class="btn ico"
                  :title="say(act.label)"
                  :aria-label="say(act.label)"
                  :data-test="`button-${act.id}`"
                  @click="emit('open', act)"
                >
                  {{ ICON[act.verb] }}
                </button>
                <!-- DM-312: a search in this container's log -->
                <button
                  v-if="searchable"
                  type="button"
                  class="btn ico"
                  :title="t('comp.search')"
                  :aria-label="t('comp.search')"
                  :data-test="`search-${entry.entry}-${container.service}`"
                  @click="emit('search', containerOf(entry.entry, container.service))"
                >
                  ⌕
                </button>
              </span>
            </div>
          </template>
        </div>
        <slot name="card" :card="service.stack" :containers="containersOf(service.stack)" />
      </ComponentCard>
    </template>

    <template v-else>
      <p v-if="known.server.stacks === null" class="empty" data-test="stands">
        {{ t('fleet.no_data') }}
      </p>
      <p v-else-if="known.server.stacks.length === 0" class="empty" data-test="stands">
        {{ t('server.nothing_stands') }}
      </p>
      <div v-else data-test="stands">
        <div v-for="part in known.server.stacks" :key="part.stack" class="comp">
          <div class="row head-row" :data-test="`stack-${part.stack}`">
            <span class="st" :class="ring([part])"></span>
            <span class="n">{{ part.stack }}</span>
            <span class="mono mu">{{ shortRelease(part.release) ?? t('fleet.no_data') }}</span>
            <span class="m">{{ containersLine([part]) }}</span>
            <span class="r icons">
              <button
                v-for="act in stackActs([part])"
                :key="act.id"
                type="button"
                class="btn ico"
                :title="say(act.label)"
                :aria-label="say(act.label)"
                :data-test="`button-${act.id}`"
                @click="emit('open', act)"
              >
                {{ ICON[act.verb] }}
              </button>
            </span>
          </div>
          <StackWarnings :warned="warnedOf(known.server, part.stack)" :stack="part.stack" />
          <div class="ctrs">
            <template v-for="entry in part.entries ?? []" :key="entry.entry">
              <div
                v-for="service in entry.services ?? []"
                :key="[entry.entry, service.service].join(' ')"
                class="ctr"
                :data-test="`container-${entry.entry}-${service.service}`"
              >
                <span class="cdot" :class="serviceRing(service)"></span>
                <span class="n mono">{{ service.service }}</span>
                <span class="m">{{ jobState(entry, service) ?? serviceState(service) }}</span>
                <span class="r icons">
                  <button
                    v-for="act in acts(entry, service)"
                    :key="act.id"
                    type="button"
                    class="btn ico"
                    :title="say(act.label)"
                    :aria-label="say(act.label)"
                    :data-test="`button-${act.id}`"
                    @click="emit('open', act)"
                  >
                    {{ ICON[act.verb] }}
                  </button>
                  <!-- DM-312: a search in this container's log -->
                  <button
                    v-if="searchable"
                    type="button"
                    class="btn ico"
                    :title="t('comp.search')"
                    :aria-label="t('comp.search')"
                    :data-test="`search-${entry.entry}-${service.service}`"
                    @click="emit('search', containerOf(entry.entry, service.service))"
                  >
                    ⌕
                  </button>
                </span>
              </div>
            </template>
          </div>
          <slot
            name="card"
            :card="part.stack"
            :containers="
              (part.entries ?? []).flatMap((entry) =>
                (entry.services ?? []).map((service) => containerOf(entry.entry, service.service)),
              )
            "
          />
        </div>
      </div>
    </template>

    <!-- DM-328: a stack of the passport no component names -->
    <ComponentCard
      v-for="stack in extra ?? []"
      :key="`extra-${stack}`"
      :server-id="serverId"
      :card="stack"
      :test-id="`comp-${stack}`"
      :warned="warnedOf(known.server, stack)"
    >
      <template #line>
        <div class="row head-row">
          <span class="st half"></span>
          <span class="n">{{ stack }}</span>
          <span class="m">{{ t('cards.not_installed') }}</span>
        </div>
      </template>
      <slot name="card" :card="stack" :containers="[]" />
    </ComponentCard>
  </section>
</template>

<style scoped>
/* the board "Сервер — тестовый": a component a line, its buttons at its right
   in one row that never wraps; its parts and containers under it, compact --
   a dot, a name, the state, the icons at the right */
.comp {
  border-bottom: 1px solid var(--bd);
}
.comp:last-child {
  border-bottom: none;
}
.head-row {
  border-bottom: none;
  align-items: center;
  flex-wrap: nowrap;
}
.head-row .m {
  margin-left: 4px;
  flex: 1 1 auto;
  min-width: 0;
}
.icons {
  display: flex;
  flex-wrap: nowrap;
  gap: 6px;
  margin-left: auto;
}
.ctrs {
  padding: 0 16px 12px 44px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.ctr {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  margin: 0;
}
.ctr .n {
  font-size: 12px;
  color: var(--hi);
}
.ctr .m {
  color: var(--mu);
}
.ctr .r {
  margin-left: auto;
}
.cdot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex: 0 0 8px;
  background: var(--mu);
}
.cdot.ok {
  background: var(--ok);
}
.cdot.bad {
  background: var(--err);
}
.entry-row .n {
  font-weight: 600;
}
.btn.ico {
  min-width: 26px;
  height: 26px;
  padding: 0 6px;
  justify-content: center;
  font-size: 12px;
}
.head-row .btn.main {
  font-size: 12px;
  padding: 4px 12px;
}
.hint {
  margin: 4px 0 0;
  color: var(--mu);
  font-size: 12px;
}
</style>
