<script setup lang="ts">
// "Inside" (FIX DM-344, the approved mock-up): what stands on the server, a
// fold each -- the product, every service the snapshot names, the machine,
// the packages -- in the snapshot's order and under the names the server
// gives: a stack by its stack name, a container by its service name and its
// `<entry>:<service>`, a slot by its slot. As many folds and rows as the data
// holds; no name of the Panel's own for any of them. A row's buttons are the
// acts the server gives this person (src/actions.ts), by the row's state. A
// machine that does not say its components: the stacks as the box measured
// them. `extra` -- the stacks of the passport no component names.
import ActIcon from './ActIcon.vue'
import { computed } from 'vue'
import { PACKAGES } from '../history'
import { useI18n } from 'vue-i18n'
import CopyValue from './CopyValue.vue'
import {
  commitOf,
  containerActs,
  containerOf,
  entryActs,
  logsAct,
  shortRelease,
  type Act,
  type Entry,
  type Known,
  type Service,
  type Stack,
  type Text,
} from '../actions'
import {
  behindHead,
  newerMachines,
  partsOf,
  partWell,
  productOf,
  releaseOf,
  servicesOf,
  stacksOf,
  type Brand,
  machineAct,
} from '../components'
import { awaitingFresh, measured, type MachinePart } from '../fleet'
import { cardKey, remember, remembered } from '../remembered'
import { ago, dayAndTime } from '../when'

const props = defineProps<{
  known: Known
  // DM-246: during the first installation the machine's parts are coming up
  noParts?: boolean
  extra?: string[]
  // DM-326: the lock reached the passport's version of these services
  reached?: Record<string, string>
}>()
const emit = defineEmits<{ open: [act: Act] }>()
const { t, te, locale } = useI18n()
// the passport's section of the packages, as the passport names it
const MACHINE = 'server'

type Look = 'ok' | 'bad' | 'half' | 'idle'
interface Row {
  key: string
  look: Look
  name: string
  // the technical name under it; null -- the name is all there is
  code: string | null
  state: string
  acts: Act[]
}
interface Fold {
  // the card of the passport it leads to, and the key it is remembered by
  card: string
  title: string
  note: string
  look: Look
  state: string
  hash: string | null
  link: 'details' | 'change' | null
  // the fold's own deed, a button in its line (the machine's update)
  act: Act | null
  open: boolean
  rows: Row[]
  foot: string | null
}

function say(text: Text): string {
  return t(text.key, text.params ?? {})
}
function when(moment: string): string {
  return dayAndTime(moment, t, locale.value, new Date(), true)
}

const serverId = computed(() => props.known.server.id)
const components = computed(() => props.known.server.components ?? null)
const product = computed(() => productOf(props.known))
const stale = computed(() => props.known.server.stale ?? null)
const restStale = computed(() => stale.value !== null && stale.value.verb !== 'self-update')

// --- a container ---------------------------------------------------------------
function jobOf(entry: Entry, service: Service) {
  return (entry.jobs ?? []).find((job) => job.service === service.service) ?? null
}
function serviceLook(entry: Entry, service: Service): Look {
  if (service.health === 'unhealthy' || service.state === 'dead') return 'bad'
  if (jobOf(entry, service) !== null) return service.state === 'running' ? 'ok' : 'idle'
  return service.state === 'running' ? 'ok' : 'half'
}
function serviceState(entry: Entry, service: Service): string {
  const job = jobOf(entry, service)
  if (job !== null) {
    return job.last ? t('comp.job.done', { at: when(job.last.at) }) : t('comp.job.never')
  }
  const key = `ctr.state.${service.state}`
  const word = te(key) ? t(key) : service.state
  if (service.health === 'unhealthy') return `${word} · ${t('ctr.unhealthy')}`
  if (service.health === 'starting') return `${word} · ${t('ctr.starting')}`
  return word
}
// A one-shot job is no long-running service: no start, stop, restart of it.
function serviceActs(entry: Entry, service: Service): Act[] {
  const found = jobOf(entry, service) === null ? containerActs(props.known, entry, service) : []
  const logs = logsAct(props.known, entry, service)
  return logs ? [...found, logs] : found
}

function rowsOf(stacks: Stack[], whole: boolean): Row[] {
  const rows: Row[] = []
  for (const entry of stacks.flatMap((stack) => stack.entries ?? [])) {
    const acts = whole ? entryActs(props.known, entry) : []
    if (acts.length > 0) {
      rows.push({
        key: `entry ${entry.entry}`,
        look: lookOf([entry]),
        name: entry.entry,
        code: null,
        state: t(
          'inside.whole',
          { n: (entry.services ?? []).length },
          (entry.services ?? []).length,
        ),
        acts,
      })
    }
    if (entry.services === null) {
      rows.push({
        key: `none ${entry.entry}`,
        look: 'half',
        name: entry.entry,
        code: null,
        state: t('ctr.no_data'),
        acts: [],
      })
    }
    for (const service of entry.services ?? []) {
      rows.push({
        key: `${entry.entry} ${service.service}`,
        look: serviceLook(entry, service),
        name: service.service,
        code: containerOf(entry.entry, service.service),
        state: serviceState(entry, service),
        acts: serviceActs(entry, service),
      })
    }
  }
  return rows
}

function lookOf(entries: { services: Service[] | null }[]): Look {
  if (entries.length === 0 || entries.some((e) => e.services === null)) return 'half'
  const all = entries.flatMap((e) => e.services ?? [])
  return all.some((s) => s.health === 'unhealthy' || s.state === 'dead') ? 'bad' : 'ok'
}

// "N parts" and how they are: all working, or how many are not.
function stackFold(
  card: string,
  release: string | null,
  stacks: Stack[],
  whole: boolean,
  more: string | null,
  link: Fold['link'],
  open: boolean,
): Fold {
  const containers = stacks.flatMap((s) => s.services ?? [])
  const unknown = stacks.length === 0 || stacks.some((s) => s.services === null)
  const ill = containers.filter((s) => s.health === 'unhealthy' || s.state === 'dead').length
  const note = [
    restStale.value ? t('comp.updating') : release,
    unknown ? null : t('inside.parts', { n: containers.length }, containers.length),
    more,
  ].filter((part): part is string => !!part)
  return {
    card,
    title: card,
    note: note.join(' · '),
    look: unknown ? 'half' : ill > 0 ? 'bad' : 'ok',
    state: unknown
      ? t('fleet.no_data')
      : ill > 0
        ? t('inside.ill', { n: ill })
        : t('inside.all_working'),
    hash: null,
    link,
    act: null,
    open: shownOpen(card, open),
    rows: rowsOf(stacks, whole),
    foot: props.reached?.[card]
      ? t('comp.service.reached', { version: props.reached[card] ?? '' })
      : null,
  }
}

// --- the machine ---------------------------------------------------------------
const machineVersion = computed(
  () => props.known.server.machine_version ?? components.value?.machine.version ?? null,
)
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
const machineFold = computed((): Fold => {
  const parts = props.noParts ? null : partsOf(props.known)
  const newest = newerMachines(props.known)[0] ?? null
  const ill = (parts ?? []).filter((p) => !partWell(p)).length
  const version =
    stale.value?.verb === 'self-update'
      ? t('comp.updating')
      : awaitingFresh(props.known.server)
        ? t('fleet.awaiting_fresh')
        : (machineVersion.value ?? t('fleet.no_data'))
  return {
    card: MACHINE,
    title: t('comp.machine.name'),
    note: `${version} · ${
      newest === null ? t('comp.machine.latest') : t('comp.machine.newer', { tag: newest })
    }`,
    look: parts === null ? 'idle' : ill > 0 ? 'bad' : 'ok',
    state:
      parts === null
        ? t('inside.coming_up')
        : ill > 0
          ? t('inside.ill', { n: ill })
          : t('inside.all_working'),
    hash: null,
    link: 'details',
    // the owner's word 22.12: the machine's update stands with the machine
    act: machineAct(props.known),
    open: shownOpen(MACHINE, false),
    rows: (parts ?? []).map((part) => ({
      key: part.part,
      look: partWell(part) ? 'ok' : 'bad',
      name: partName(part),
      code: part.part,
      state: partState(part),
      acts: [],
    })),
    foot: parts ? t('comp.machine.note') : null,
  }
})

// --- the packages ----------------------------------------------------------------
function slotState(slot: Brand): string {
  const release = releaseOf(slot.release)
  const short = shortRelease(commitOf(release ?? '')) ?? t('fleet.no_data')
  const dated =
    measured(slot.remote) && slot.remote.head && release !== null
      ? slot.remote.head.commit.startsWith(commitOf(release))
        ? when(slot.remote.head.committed_at)
        : null
      : null
  const behind = behindHead(release, slot.remote) ? t('comp.brand.behind') : null
  return [short, dated, behind].filter((part): part is string => !!part).join(' · ')
}
const packagesFold = computed((): Fold | null => {
  const brand = components.value?.brand ?? []
  if (brand.length === 0) return null
  const first = brand[0] as Brand
  const branch = brand.find((b) => b.kind === 'branch')?.ref ?? null
  return {
    card: PACKAGES,
    title: PACKAGES,
    note: [
      product.value?.instance ?? null,
      branch === null ? null : t('comp.brand.branch', { branch }),
    ]
      .filter((part): part is string => !!part)
      .join(' · '),
    look: 'ok',
    state: restStale.value ? t('comp.updating') : t('inside.working'),
    hash: restStale.value ? null : shortRelease(commitOf(releaseOf(first.release) ?? '')),
    link: 'change',
    act: null,
    open: shownOpen(PACKAGES, false),
    rows: brand.map((slot) => ({
      key: slot.slot,
      look: 'ok',
      name: slot.slot,
      code: null,
      state: slotState(slot),
      acts: [],
    })),
    foot: null,
  }
})

// --- every fold, in the snapshot's order ------------------------------------------
const folds = computed((): Fold[] => {
  const found: Fold[] = []
  if (components.value) {
    const p = product.value
    if (p) {
      const stacks = stacksOf(props.known, 'product')
      const entries = stacks.flatMap((s) => s.entries ?? [])
      found.push(
        stackFold(
          p.stack,
          shortRelease(releaseOf(p.release)),
          stacks,
          // one entry: the product's restart and stop are among the actions
          entries.length > 1,
          p.kind === 'commit' ? t('comp.product.kind_commit', { commit: p.ref.slice(0, 7) }) : null,
          null,
          true,
        ),
      )
    }
    for (const service of servicesOf(props.known)) {
      const locked = shortRelease(releaseOf(service.locked)) ?? t('fleet.no_data')
      found.push(
        stackFold(
          service.stack,
          shortRelease(releaseOf(service.release)),
          stacksOf(props.known, service.stack),
          true,
          service.tried
            ? t(service.by_passport ? 'comp.service.by_passport' : 'comp.service.tried', { locked })
            : null,
          'details',
          false,
        ),
      )
    }
  } else {
    for (const part of props.known.server.stacks ?? []) {
      found.push(stackFold(part.stack, shortRelease(part.release), [part], true, null, null, true))
    }
  }
  found.push(machineFold.value)
  if (packagesFold.value) found.push(packagesFold.value)
  for (const stack of props.extra ?? []) {
    found.push({
      card: stack,
      title: stack,
      note: t('cards.not_installed'),
      look: 'idle',
      state: '',
      hash: null,
      link: 'details',
      act: null,
      open: false,
      rows: [],
      foot: null,
    })
  }
  return found
})
// nothing measured, nothing installed: said in a line of its own
const nothing = computed(() => {
  if (components.value) return null
  if (props.known.server.stacks === null) return t('fleet.no_data')
  return props.known.server.stacks.length === 0 ? t('server.nothing_stands') : null
})

// --- a fold open or shut: this browser's, per server and card (DM-328) --------------
function shownOpen(card: string, byDefault: boolean): boolean {
  const kept = remembered(cardKey(serverId.value, card))
  return kept === '' ? byDefault : kept === 'open'
}
function toggled(fold: Fold, event: Event): void {
  const open = (event.target as HTMLDetailsElement).open
  const key = cardKey(serverId.value, fold.card)
  if (open === fold.open) return
  remember(key, open ? 'open' : 'shut')
}
</script>

<template>
  <section class="inside" data-test="installed">
    <h2>{{ t('inside.title') }}</h2>
    <p v-if="nothing" class="foot" data-test="stands">{{ nothing }}</p>
    <details
      v-for="fold in folds"
      :key="fold.card"
      :open="fold.open"
      :data-test="`comp-${fold.card}`"
      @toggle="toggled(fold, $event)"
    >
      <summary :data-test="`fold-${fold.card}`">
        <span class="ti">{{ fold.title }}</span>
        <span v-if="fold.note" class="nt" :data-test="`note-${fold.card}`">{{ fold.note }}</span>
        <span v-if="fold.state" class="sa" :class="fold.look" :data-test="`state-${fold.card}`"
          >● {{ fold.state }}</span
        >
        <CopyValue
          v-if="fold.hash"
          :text="fold.hash"
          :title="t('inside.copy_commit')"
          mono
          :test-id="`hash-${fold.card}`"
        />
        <button
          v-if="fold.act"
          type="button"
          class="btn sm act"
          :disabled="fold.act.off !== null"
          :title="fold.act.off ? say(fold.act.off) : fold.act.why ? say(fold.act.why) : undefined"
          :data-test="`button-${fold.act.id}`"
          @click.prevent="emit('open', fold.act)"
        >
          {{ t('inside.update') }}
        </button>
        <RouterLink
          v-if="fold.link"
          class="go"
          :to="{
            name: 'server',
            params: { serverId },
            query: { tab: 'passport', part: fold.card === PACKAGES ? 'brand' : fold.card },
          }"
          :data-test="`link-${fold.card}`"
          >{{ fold.link === 'change' ? t('inside.change') : t('inside.details') }}</RouterLink
        >
      </summary>
      <div :data-test="`body-${fold.card}`">
        <div v-for="row in fold.rows" :key="row.key" class="irow" :data-test="`row-${row.key}`">
          <span class="dt" :class="row.look" aria-hidden="true">●</span>
          <span class="who">
            <b>{{ row.name }}</b>
            <code v-if="row.code">{{ row.code }}</code>
          </span>
          <span class="how">{{ row.state }}</span>
          <span v-if="row.acts.length" class="bt">
            <button
              v-for="act in row.acts"
              :key="act.id"
              type="button"
              class="btn sm ico"
              :disabled="act.off !== null"
              :title="act.off ? `${say(act.label)} — ${say(act.off)}` : say(act.label)"
              :aria-label="say(act.label)"
              :data-test="`button-${act.id}`"
              @click="emit('open', act)"
            >
              <ActIcon :verb="act.verb" />
            </button>
          </span>
        </div>
        <p v-if="fold.foot" class="foot" :data-test="`foot-${fold.card}`">{{ fold.foot }}</p>
        <p v-else-if="!fold.rows.length" class="foot">{{ t('inside.no_rows') }}</p>
      </div>
    </details>
  </section>
</template>
