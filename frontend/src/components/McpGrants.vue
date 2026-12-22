<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import { personName, type Person } from '../access'
import { useMeStore } from '../stores/me'
import ApiErrorNote from './ApiErrorNote.vue'

// DM-249: who may connect an AI assistant to the Panel -- the right `mcp`
// of the Panel's grants, given and taken by the superadmin alone. A row a
// person of the Panel (GET /users; the deactivated are not shown), a switch
// each: on -- POST /panel-grants, off -- the revoke of the person's grant in
// force. The superadmin holds the right always: the API's list of people has
// no mark of one, the Panel has one superadmin and this page is theirs -- so
// the row of the person signed in is the superadmin's. A refusal is said
// under the row, the switch stays where the API left it.
const GRANT = 'mcp'

interface User extends Person {
  id: string
  deactivated_at: string | null
}
interface Grant {
  id: string
  user_id: string
  grant: string
  revoked_at: string | null
}

const { t } = useI18n()
const api = useApi()
const { me } = storeToRefs(useMeStore())
const users = ref<User[]>([])
const grants = ref<Grant[]>([])
const error = ref<unknown>(null)
const failed = ref<Record<string, unknown>>({})
const going = ref<Record<string, boolean>>({})

const people = computed(() => users.value.filter((user) => user.deactivated_at === null))
function held(user: User): Grant | null {
  return (
    grants.value.find(
      (grant) => grant.user_id === user.id && grant.grant === GRANT && grant.revoked_at === null,
    ) ?? null
  )
}
function always(user: User): boolean {
  return me.value?.is_superadmin === true && me.value.user.id === user.id
}

async function load(): Promise<void> {
  error.value = null
  try {
    const [list, given] = await Promise.all([
      api.get<User[]>('/api/v1/users'),
      api.get<Grant[]>('/api/v1/panel-grants'),
    ])
    users.value = list
    grants.value = given
  } catch (failure: unknown) {
    error.value = failure
  }
}

async function toggle(user: User, event: Event): Promise<void> {
  const box = event.target as HTMLInputElement
  const now = held(user)
  if (going.value[user.id]) {
    box.checked = now !== null
    return
  }
  going.value = { ...going.value, [user.id]: true }
  failed.value = { ...failed.value, [user.id]: null }
  try {
    if (now === null) {
      const made = await api.post<Grant>('/api/v1/panel-grants', { user_id: user.id, grant: GRANT })
      grants.value = [...grants.value, made]
    } else {
      const ended = await api.post<Grant>(apiPath`/api/v1/panel-grants/${now.id}/revoke`)
      grants.value = grants.value.map((grant) => (grant.id === now.id ? ended : grant))
    }
  } catch (failure: unknown) {
    failed.value = { ...failed.value, [user.id]: failure }
  } finally {
    going.value = { ...going.value, [user.id]: false }
    // the switch says what the API holds, not what was pressed
    box.checked = held(user) !== null
  }
}

onMounted(load)
</script>

<template>
  <section class="box mcp" data-test="mcp-grants">
    <h2>{{ t('admins.mcp.title') }}</h2>
    <p class="lead">{{ t('admins.mcp.lead') }}</p>
    <ApiErrorNote v-if="error" :error="error" />
    <div v-for="user in people" :key="user.id" class="mrow" :data-test="`mcp-${user.telegram_id}`">
      <div class="line">
        <span class="who">
          <span class="n">{{ personName(user) }}</span>
          <span v-if="user.username" class="m">@{{ user.username }}</span>
        </span>
        <span v-if="always(user)" class="m" data-test="mcp-always">{{
          t('admins.mcp.always')
        }}</span>
        <input
          type="checkbox"
          role="switch"
          class="sw"
          :aria-label="t('admins.mcp.switch', { name: personName(user) })"
          :checked="always(user) || held(user) !== null"
          :disabled="always(user) || going[user.id] === true"
          data-test="mcp-switch"
          @change="toggle(user, $event)"
        />
      </div>
      <ApiErrorNote v-if="failed[user.id]" :error="failed[user.id]" />
    </div>
  </section>
</template>

<style scoped>
.mcp .lead {
  margin: 0 0 8px;
  color: var(--mu);
  font-size: 13px;
  max-width: 760px;
}
.mrow {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 0;
  border-top: 1px solid var(--bd);
}
.line {
  display: flex;
  align-items: center;
  gap: 12px;
}
.who {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 10px;
  min-width: 0;
  margin-right: auto;
}
.n {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.m {
  color: var(--mu);
  font-size: 12px;
  overflow-wrap: anywhere;
}
</style>
