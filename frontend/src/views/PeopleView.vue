<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import { inviteState, personName, type Invite, type Member, type Project } from '../access'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import { useMeStore } from '../stores/me'
import { date } from '../when'
import { PERMISSIONS } from '../words'

// People and rights (DM-221, the canvas' board "Люди и права"): who may do
// what in a project -- a row a person, a column a permission of the
// project; the Panel's owner has all of them everywhere; an invitation not
// yet taken -- its rights and until when its link works. Reading only: the
// rights are changed on the project's page ("Изменить" of a person).
const { t, locale } = useI18n()
const api = useApi()
const { me } = storeToRefs(useMeStore())

const projects = ref<Project[]>([])
const chosen = ref<string>('')
const members = ref<Member[] | null>(null)
const invites = ref<Invite[]>([])
const error = ref<unknown>(null)

const mine = computed(() => me.value?.projects ?? [])
const holdsPeople = computed(
  () =>
    me.value?.is_superadmin === true ||
    (mine.value.find((a) => a.project.id === chosen.value)?.permissions ?? []).includes('people'),
)

async function loadProjects(): Promise<void> {
  try {
    projects.value = await api.get<Project[]>('/api/v1/projects')
    chosen.value = projects.value.find((p) => !p.archived_at)?.id ?? projects.value[0]?.id ?? ''
  } catch (failure: unknown) {
    error.value = failure
  }
}

async function loadPeople(): Promise<void> {
  if (!chosen.value) return
  members.value = null
  invites.value = []
  try {
    const base = apiPath`/api/v1/projects/${chosen.value}`
    members.value = await api.get<Member[]>(apiPath`${base}/members`)
    if (holdsPeople.value) {
      const all = await api.get<Invite[]>(apiPath`${base}/invites`)
      invites.value = all.filter((item) => inviteState(item, new Date()) === 'active')
    }
    error.value = null
  } catch (failure: unknown) {
    error.value = failure
  }
}

watch(chosen, () => void loadPeople())
onMounted(() => void loadProjects())
</script>

<template>
  <main class="wrap people">
    <div class="head">
      <h1>{{ t('people.heading') }}</h1>
      <label v-if="projects.length" class="right mu" for="proj">{{ t('people.project') }}</label>
      <select v-if="projects.length" id="proj" v-model="chosen" data-test="people-project">
        <option v-for="project in projects" :key="project.id" :value="project.id">
          {{ project.name }}
        </option>
      </select>
    </div>
    <p class="lead">{{ t('people.lead') }}</p>
    <ApiErrorNote v-if="error" :error="error" />
    <div v-if="!error && projects.length === 0" class="box">
      <p class="empty" data-test="no-projects">{{ t('projects.none') }}</p>
    </div>
    <div v-else-if="members === null && !error" class="cards" aria-busy="true">
      <div class="card"><div class="skeleton"></div></div>
    </div>
    <div v-else-if="members" class="tbl matrix">
      <table data-test="people">
        <thead>
          <tr>
            <th scope="col">{{ t('people.person') }}</th>
            <th v-for="permission in PERMISSIONS" :key="permission" scope="col">
              {{ t(`w.perm.${permission}.short`) }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="me?.is_superadmin" data-test="owner">
            <td>
              <div class="n">{{ t('people.you') }}</div>
              <div class="m">{{ t('people.owner') }}</div>
            </td>
            <td :colspan="PERMISSIONS.length">
              <span class="all">{{ t('people.everything') }}</span>
            </td>
          </tr>
          <tr
            v-for="member in members"
            :key="member.user.id"
            :data-test="`person-${member.user.telegram_id}`"
          >
            <td>
              <RouterLink class="n" :to="{ name: 'project', params: { projectId: chosen } }">{{
                personName(member.user)
              }}</RouterLink>
              <div class="m">
                {{ member.is_admin ? t('people.admin') : t('people.member') }}
              </div>
            </td>
            <td v-for="permission in PERMISSIONS" :key="permission">
              <span
                v-if="member.effective.includes(permission)"
                class="yes"
                :aria-label="t('people.yes')"
                >✓</span
              >
              <span v-else class="no" :aria-label="t('people.no')">—</span>
            </td>
          </tr>
          <tr v-for="item in invites" :key="item.id" :data-test="`pending-${item.id}`">
            <td>
              <div class="n">{{ t('people.invited') }}</div>
              <div class="m">{{ t('people.until', { date: date(item.expires_at, locale) }) }}</div>
            </td>
            <td v-for="permission in PERMISSIONS" :key="permission">
              <span v-if="item.permissions.includes(permission)" class="yes">✓</span>
              <span v-else class="no">—</span>
            </td>
          </tr>
          <tr v-if="members.length === 0 && invites.length === 0 && !me?.is_superadmin">
            <td :colspan="PERMISSIONS.length + 1" class="empty">{{ t('project.nobody') }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="legend">
      <span v-for="permission in PERMISSIONS" :key="permission"
        ><b>{{ t(`w.perm.${permission}.short`) }}</b> — {{ t(`w.perm.${permission}.hint`) }}</span
      >
    </div>
  </main>
</template>
