<script setup lang="ts">
// The keys of the passport in one card of the server's page (DM-328, the
// owner's word 20.12): those of the card's own stack (`src/cards.ts`) -- each
// with its value in the open and its button (moved from the passport's page:
// DM-158, DM-246, DM-268, DM-310, DM-323); what the version declares and the
// passport lacks, empty with "Set"; what the version does not read, marked,
// with "Remove". "Server" holds the server's fields, the domains of the
// product, the options, the TLS and the checks of the machine; an option that
// switches a stack on is a switch in that stack's card too -- the same field.
import ActIcon from './ActIcon.vue'
import { computed, inject } from 'vue'
import { useI18n } from 'vue-i18n'
import CopyButton from './CopyButton.vue'
import LiveButton from './LiveButton.vue'
import { ROLE_OPEN, usePassportEdit } from '../passportEdit'
import { BRAND, SERVER, cardOfField, cardOfWanted, optionStacks } from '../cards'
import { dotted, ruleOf, shown, spaced, textOf, whyOf, type Field } from '../passport'

const props = defineProps<{ card: string; product: string | null }>()
const edit = usePassportEdit()
const { t, te, locale } = useI18n()

const passport = computed(() => (shown(edit.passport.value) ? edit.passport.value : null))
const fact = computed(() => edit.fact.value)
const server = computed(() => props.card === SERVER)

// The server's own fields first, in the order of the canvas; the rest as the
// passport has them.
const FIRST = ['server.name', 'server.role', 'product.ref', 'domains', 'options', 'languages']
function rank(field: Field): number {
  const path = dotted(field.path)
  const at = FIRST.findIndex((p) => path === p || path.startsWith(`${p}.`))
  return at < 0 ? FIRST.length : at
}

const fields = computed(() =>
  (passport.value?.fields ?? [])
    // the checks and the options -- switches of their own
    .filter((field) => !dotted(field.path).startsWith('policies.checks.'))
    .filter((field) => dotted(field.path) !== 'options')
    .filter((field) => cardOfField(field, fact.value, props.product) === props.card)
    .map((field, at) => ({ field, at }))
    .sort((a, b) => rank(a.field) - rank(b.field) || a.at - b.at)
    .map(({ field }) => field),
)
const secrets = computed(() =>
  props.card === SERVER || props.card === BRAND
    ? []
    : (passport.value?.secrets ?? []).filter((item) => item.stack === props.card),
)
const lacking = computed(() =>
  edit.lacking.value.filter(
    (item) =>
      item.kind !== 'option' && cardOfWanted(item, fact.value, props.product) === props.card,
  ),
)
const notRead = computed(() => new Set(edit.notRead.value))

// The options: on the server's card all of them -- the passport's and those
// the version declares; on a stack's card the ones that switch it on.
const options = computed(() => {
  const on = edit.optionsNow()
  const declared = (fact.value?.options ?? []).map((o) => o.name)
  const mine = optionStacks(fact.value, props.product)
  const all = [...new Set([...declared, ...on])]
  return all
    .filter((name) => (server.value ? true : mine.get(name) === props.card))
    .map((name) => ({ name, on: on.includes(name) }))
})

function toggleOption(name: string, on: boolean): Promise<boolean> {
  const now = edit.optionsNow()
  return edit.putOptions(on ? now.filter((o) => o !== name) : [...now, name])
}

// changed by DM-344 (the owner's word 21.12): a key is named as the passport
// names it -- no word of the Panel's in its place
const roleOpen = inject(ROLE_OPEN, null)

// a field's key as the card says it: a parameter without `params.<stack>`
function keyOf(field: Field): string {
  return field.path[0] === 'params' ? field.path.slice(2).join('.') : dotted(field.path)
}

function valueText(field: Field): string {
  if (dotted(field.path) === 'server.role' && typeof field.value === 'string') {
    return te(`w.role.${field.value}`) ? t(`w.role.${field.value}`) : field.value
  }
  if (typeof field.value === 'boolean') return field.value ? t('passport.on') : t('passport.off')
  if (dotted(field.path) === 'options' && Array.isArray(field.value)) {
    return field.value.map((o) => String(o)).join(' · ')
  }
  return textOf(field.value)
}

// The role is the owner's (DM-158 A): shown, never a button.
function changeable(field: Field): boolean {
  return edit.editable.value && !['server.role', 'server.name'].includes(dotted(field.path))
}
</script>

<template>
  <div v-if="passport" class="keys" :data-test="`keys-${card}`">
    <!-- DM-323: what the version declares, being read or not to be read -->
    <template v-if="server && edit.declared.value">
      <p v-if="edit.declared.value.state === 'reading'" class="mu" data-test="declared-reading">
        <span class="spin small"></span>
        {{ t('passport.declared.reading', { ref: edit.declared.value.ref }) }}
      </p>
      <p
        v-else-if="edit.declared.value.state === 'unavailable'"
        class="mu"
        data-test="declared-unavailable"
      >
        {{ t('passport.declared.unavailable', { ref: edit.declared.value.ref }) }}
      </p>
      <!-- DM-380: a branch read anew -- the fields below are of the last
           reading while it goes; one that did not go says why -->
      <p
        v-if="edit.declared.value.again?.state === 'reading'"
        class="mu"
        data-test="declared-again"
      >
        <span class="spin small"></span>
        {{ t('passport.declared.again', { ref: edit.declared.value.ref }) }}
      </p>
      <p
        v-else-if="edit.declared.value.again?.state === 'failed'"
        class="mu"
        data-test="declared-again-failed"
      >
        {{
          t('passport.declared.again_failed', {
            ref: edit.declared.value.ref,
            why: whyOf(edit.declared.value.again.why, t, locale),
          })
        }}
      </p>
    </template>
    <div
      v-for="field in fields"
      :key="dotted(field.path)"
      class="f"
      :data-test="`field-${dotted(field.path)}`"
    >
      <span class="k"
        ><code>{{ keyOf(field) }}</code></span
      >
      <span class="sec">
        <span class="val mono">{{ valueText(field) }}</span>
        <span v-if="notRead.has(dotted(field.path))" class="cap warn" data-test="unread-mark">{{
          t('passport.declared.unread', { ref: edit.productRef.value ?? '' })
        }}</span>
        <CopyButton v-if="field.path[0] === 'params'" :text="valueText(field)" icon />
        <button
          v-if="changeable(field)"
          type="button"
          class="btn sm ico"
          data-test="edit"
          @click="edit.startField(field)"
          :title="t('passport.edit')"
          :aria-label="t('passport.edit')"
        >
          <ActIcon verb="edit" />
        </button>
        <!-- DM-344: the role -- "Edit" for the owner alone -->
        <button
          v-if="roleOpen?.may.value && dotted(field.path) === 'server.role'"
          type="button"
          class="btn sm ico"
          data-test="role-open"
          @click="roleOpen?.open()"
          :title="t('passport.edit')"
          :aria-label="t('passport.edit')"
        >
          <ActIcon verb="edit" />
        </button>
        <button
          v-if="edit.editable.value && notRead.has(dotted(field.path))"
          type="button"
          class="btn sm ico danger"
          :data-test="`remove-${dotted(field.path)}`"
          @click="edit.removing.value = { path: dotted(field.path) }"
          :title="t('passport.declared.remove')"
          :aria-label="t('passport.declared.remove')"
        >
          <ActIcon verb="remove" />
        </button>
        <span v-if="ruleOf(passport, field.path)" class="cap" data-test="rule">{{
          t(`passport.rule.${ruleOf(passport, field.path)}`)
        }}</span>
      </span>
    </div>

    <!-- the options: one field, a switch each -->
    <div
      v-for="option in options"
      :key="`option-${option.name}`"
      class="f"
      :data-test="`option-${option.name}`"
    >
      <span class="k"
        ><code>{{ option.name }}</code
        ><span class="mu"> · {{ t('cards.option') }}</span></span
      >
      <span class="sec">
        <span :class="option.on ? 'val' : 'cap warn'">{{
          option.on ? t('passport.on') : t('passport.off')
        }}</span>
        <span
          v-if="notRead.has(`options.${option.name}`)"
          class="cap warn"
          data-test="unread-mark"
          >{{ t('passport.declared.unread', { ref: edit.productRef.value ?? '' }) }}</span
        >
        <LiveButton
          v-if="edit.editable.value"
          :act="() => toggleOption(option.name, option.on)"
          :disabled="edit.busy.value"
          :busy="t('live.saving')"
          :test-id="`switch-option-${option.name}`"
          >{{ option.on ? t('passport.check_turn_off') : t('passport.check_turn_on') }}</LiveButton
        >
        <button
          v-if="edit.editable.value && notRead.has(`options.${option.name}`)"
          type="button"
          class="btn sm ico danger"
          :data-test="`remove-options.${option.name}`"
          @click="edit.removing.value = { path: `options.${option.name}` }"
          :title="t('passport.declared.remove')"
          :aria-label="t('passport.declared.remove')"
        >
          <ActIcon verb="remove" />
        </button>
      </span>
    </div>

    <!-- DM-323: what the version declares and the passport lacks -->
    <div
      v-for="item in lacking"
      :key="dotted(item.path)"
      class="f"
      :data-test="`wanted-${dotted(item.path)}`"
    >
      <code class="k">{{
        item.path[0] === 'domains' ? dotted(item.path) : item.path.slice(2).join('.')
      }}</code>
      <span class="sec">
        <span class="mu">{{ t('passport.declared.empty') }}</span>
        <span v-if="item.when" class="cap">{{
          t('passport.declared.when', { when: item.when })
        }}</span>
        <LiveButton
          v-if="edit.editable.value"
          look="main"
          :act="() => edit.setWanted(item)"
          :disabled="edit.busy.value"
          :test-id="`set-${dotted(item.path)}`"
          >{{ t('passport.set') }}</LiveButton
        >
      </span>
    </div>

    <!-- the secrets of the stack, in the open (DM-310) -->
    <div
      v-for="item in secrets"
      :key="`${item.stack}.${item.key}`"
      class="f"
      :data-test="`secret-${item.stack}.${item.key}`"
    >
      <code class="k">{{ item.key }}</code>
      <span class="sec">
        <template v-if="item.state === 'empty' && edit.editable.value">
          <span class="mu">{{ t('passport.state.empty') }}</span>
          <button
            type="button"
            class="btn main"
            data-test="set-secret"
            @click="edit.startSecret(item.stack, item.key, null)"
          >
            {{ t('passport.set') }}
          </button>
        </template>
        <template v-else>
          <template v-if="item.value">
            <span class="val mono" data-test="secret-value-shown">{{ item.value }}</span>
            <CopyButton :text="item.value" test-id="copy-secret" icon />
            <span v-if="spaced(item.value)" class="cap warn" data-test="spaced">{{
              t('passport.spaced')
            }}</span>
          </template>
          <span v-else>{{ t(`passport.state.${item.state}`) }}</span>
          <button
            v-if="edit.editable.value && item.state === 'set'"
            type="button"
            class="btn sm ico"
            data-test="replace"
            @click="edit.startSecret(item.stack, item.key, null)"
            :title="t('passport.replace_secret')"
            :aria-label="t('passport.replace_secret')"
          >
            <ActIcon verb="edit" />
          </button>
        </template>
        <span
          v-if="notRead.has(`asked.${item.stack}.${item.key}`)"
          class="cap warn"
          data-test="unread-mark"
          >{{ t('passport.declared.unread', { ref: edit.productRef.value ?? '' }) }}</span
        >
        <button
          v-if="edit.editable.value && notRead.has(`asked.${item.stack}.${item.key}`)"
          type="button"
          class="btn sm ico danger"
          :data-test="`remove-asked.${item.stack}.${item.key}`"
          @click="edit.removing.value = { path: `asked.${item.stack}.${item.key}` }"
          :title="t('passport.declared.remove')"
          :aria-label="t('passport.declared.remove')"
        >
          <ActIcon verb="remove" />
        </button>
      </span>
    </div>

    <!-- the server's: its TLS and the checks of the machine -->
    <template v-if="server">
      <div
        v-for="part in passport.tls"
        :key="`tls.${part.key}`"
        class="f"
        :data-test="`tls-${part.key}`"
      >
        <span class="k">{{ t(`passport.tls.${part.key}`) }}</span>
        <span class="sec">
          <template v-if="part.value">
            <pre class="val mono tls" data-test="tls-value-shown">{{ part.value }}</pre>
            <CopyButton :text="part.value" test-id="copy-tls" icon />
          </template>
          <span v-else>{{ t(`passport.state.${part.state}`) }}</span>
          <button
            v-if="edit.editable.value"
            type="button"
            class="btn sm ico"
            data-test="replace"
            @click="edit.startSecret('', '', part.key)"
            :title="t('passport.replace_secret')"
            :aria-label="t('passport.replace_secret')"
          >
            <ActIcon verb="edit" />
          </button>
        </span>
      </div>
      <div v-if="edit.checks.value.length" data-test="checks">
        <p class="mu">{{ t('passport.checks_lead') }}</p>
        <div
          v-for="check in edit.checks.value"
          :key="check.name"
          class="f"
          :data-test="`check-${check.name}`"
        >
          <span class="k"
            ><code>{{ check.name }}</code
            ><small v-if="check.holds" class="mu"> · {{ check.holds }}</small
            ><small v-else class="mu"> · {{ t('passport.check_unknown') }}</small></span
          >
          <span class="sec">
            <span :class="check.on ? 'val' : 'cap warn'">{{
              check.on ? t('passport.on') : t('passport.off')
            }}</span>
            <LiveButton
              v-if="edit.editable.value"
              :act="() => edit.toggleCheck(check)"
              :disabled="edit.busy.value"
              :busy="t('live.saving')"
              :test-id="`switch-${check.name}`"
              >{{
                check.on ? t('passport.check_turn_off') : t('passport.check_turn_on')
              }}</LiveButton
            >
          </span>
        </div>
      </div>
    </template>

    <div v-if="edit.editable.value && card !== BRAND" class="grp">
      <button
        type="button"
        class="btn"
        data-test="new-secret"
        @click="edit.startSecret(server ? '' : card, '', null, false)"
      >
        {{ t('passport.new_secret') }}
      </button>
      <!-- DM-268: a new parameter, params.<stack>.<key> -->
      <button
        type="button"
        class="btn"
        data-test="new-param"
        @click="server ? edit.startParam() : edit.startParam(card)"
      >
        {{ t('passport.new_param') }}
      </button>
    </div>
  </div>
</template>
<style scoped>
/* FIX DM-344 (the mock-up's passport): a row a key -- the key as the passport
   writes it, its value, its buttons at the right; no name of the Panel's */
.keys {
  display: flex;
  flex-direction: column;
}
.keys .f {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
}
.keys .f > .k {
  flex: 0 0 300px;
  max-width: 100%;
  font-family: var(--mono);
  font-size: 13px;
  font-weight: 500;
}
.keys .f > .k code {
  font-size: 13px;
}
.keys .f > .sec {
  flex: 1 1 260px;
  min-width: 0;
  gap: 8px 12px;
}
.keys .sec > .val,
.keys .sec > span:first-child {
  flex: 1 1 200px;
  min-width: 0;
  font-family: var(--font);
  font-size: 14px;
  color: var(--hi);
  overflow-wrap: anywhere;
}
.keys .sec > .mu:first-child {
  color: var(--mu);
}
.keys .sec > .cap.warn:first-child {
  color: var(--warn);
}
.keys :deep(.btn) {
  height: 32px;
  padding: 0 16px;
  font-size: 13px;
  font-weight: 500;
}
.keys :deep(.btn:not(.main):not(.danger)) {
  color: var(--ac);
}
/* a row's deed is a mark: a square, no room taken by a word */
.keys :deep(.btn.ico) {
  width: 32px;
  height: 32px;
  padding: 0;
}
.keys > .grp {
  flex-direction: row;
  flex-wrap: wrap;
}
.keys > p,
.keys [data-test='checks'] > p {
  padding: 12px 0;
  border-top: 1px solid var(--bd);
}
pre.tls {
  margin: 0;
  max-height: 140px;
  overflow: auto;
  flex: 1 1 100%;
}
</style>
