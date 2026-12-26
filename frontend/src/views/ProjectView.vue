<script setup lang="ts">
import CopyButton from '../components/CopyButton.vue'
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import { ApiError, useApi } from '../api/client'
import { apiPath } from '../api/paths'
import {
  cell,
  inviteLink,
  inviteState,
  mayChange,
  personName,
  setToSend,
  staffTouched,
  visiblePermissions,
  type Invite,
  type Member,
  type Person,
  type Project,
} from '../access'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConfirmBox from '../components/ConfirmBox.vue'
import LiveButton from '../components/LiveButton.vue'
import ModalWindow from '../components/ModalWindow.vue'
import { byCanvas } from '../words'
import type { FleetServer } from '../fleet'
import { useMeStore } from '../stores/me'

// A project: its people and their permissions, the superadmin's admin, the
// invites. Every action goes through the API, which checks it again
// (DM-149); the page shows only what the person may do (gate DM-152).
const props = defineProps<{ projectId: string }>()
const { t, te } = useI18n()
const api = useApi()
const { me } = storeToRefs(useMeStore())

const project = ref<Project | null>(null)
const members = ref<Member[]>([])
const all = ref<string[]>([])
const invites = ref<Invite[]>([])
const users = ref<Person[]>([])
const error = ref<unknown>(null)
const missing = ref(false)

const superadmin = computed(() => me.value?.is_superadmin === true)
const held = computed(
  () =>
    me.value?.projects.find((access) => access.project.id === props.projectId)?.permissions ?? [],
)
const visible = computed(() => visiblePermissions(all.value, held.value, superadmin.value))
const givesPeople = computed(() => superadmin.value || held.value.includes('people'))
const hasAdmin = computed(() => members.value.some((member) => member.is_admin))
const strangers = computed(() =>
  users.value.filter((user) => !members.value.some((member) => member.user.id === user.id)),
)

interface Pending {
  message: string
  expected: string | null
  run: () => Promise<boolean>
}
const pending = ref<Pending | null>(null)
const editing = ref<Member | null>(null)
const chosen = ref<string[]>([])
const appoint = reactive({ userId: '', permissions: [] as string[] })
const invite = reactive({ isAdmin: false, permissions: [] as string[], ttlHours: 168 })
const link = ref<string | null>(null)
// DM-323: the windows of "appoint an admin" and of a new invitation
const appointOpen = ref(false)
const inviteOpen = ref(false)

function closeInvite(): void {
  inviteOpen.value = false
  link.value = null
}
// The project's servers, by the fleet (DM-221: the canvas' box "Серверы");
// null -- not read: the box says no data, the page goes on.
const servers = ref<FleetServer[] | null>(null)
const TTL_DAYS = [1, 7, 30]

// DM-235: the repositories the project reads through the Panel's GitHub app
// -- its own first ("the product"), always; the others the Panel's owner
// adds and removes (asked first: the servers will not update from it); the
// project's people read the list whole, with no button
interface Repo {
  repo: string
  product: boolean
}
const repos = ref<Repo[] | null>(null)
const newRepo = ref('')
const removing = ref<string | null>(null)

async function loadRepos(): Promise<void> {
  try {
    repos.value = await api.get<Repo[]>(apiPath`${base.value}/repos`)
  } catch {
    repos.value = null
  }
}

async function addRepo(): Promise<void> {
  const repo = newRepo.value.trim()
  if (!repo) return
  if (await act(() => api.post(apiPath`${base.value}/repos`, { repo }))) {
    newRepo.value = ''
    await loadRepos()
  }
}

async function removeRepo(): Promise<void> {
  const [owner, name] = (removing.value ?? '').split('/')
  if (owner && name) {
    await act(() => api.request('DELETE', apiPath`${base.value}/repos/${owner}/${name}`))
  }
  removing.value = null
  await loadRepos()
}

const base = computed(() => apiPath`/api/v1/projects/${props.projectId}`)

// A request of the page: false -- it failed, and the error is shown.
async function act(run: () => Promise<unknown>): Promise<boolean> {
  error.value = null
  try {
    await run()
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

// An action, then the page read again -- only when it went: a refusal stays
// on the screen (a reload would clear it).
async function actThenLoad(run: () => Promise<unknown>): Promise<boolean> {
  if (!(await act(run))) return false
  await load()
  return error.value === null
}

async function load(): Promise<void> {
  await act(async () => {
    try {
      const [found, people, list] = await Promise.all([
        api.get<Project>(base.value),
        api.get<Member[]>(apiPath`${base.value}/members`),
        api.get<{ permissions: string[] }>('/api/v1/permissions'),
      ])
      project.value = found
      members.value = people
      all.value = list.permissions
    } catch (failure: unknown) {
      if (failure instanceof ApiError && failure.status === 404) {
        missing.value = true
        return
      }
      throw failure
    }
    if (givesPeople.value) {
      invites.value = await api.get<Invite[]>(apiPath`${base.value}/invites`)
    }
    if (superadmin.value) {
      users.value = await api.get<Person[]>('/api/v1/users')
    }
  })
  await loadRepos()
}

function ask(message: string, expected: string | null, run: () => Promise<unknown>): void {
  pending.value = {
    message,
    expected,
    // the box stays while its request goes (its "yes" spins), then closes
    run: async () => {
      const ok = await actThenLoad(run)
      pending.value = null
      return ok
    },
  }
}

function edit(member: Member): void {
  editing.value = member
  const shown = member.is_admin ? all.value : visible.value
  chosen.value = member.permissions.filter((permission) => shown.includes(permission))
}

function save(member: Member): Promise<boolean | null> {
  const shown = member.is_admin ? all.value : visible.value
  const sent = setToSend(all.value, chosen.value, member.permissions, shown)
  const put = async () => {
    await api.put(apiPath`${base.value}/members/${member.user.id}/permissions`, {
      permissions: sent,
    })
    editing.value = null
  }
  const taken = member.permissions.filter((permission) => !sent.includes(permission))
  if (member.is_admin && taken.length > 0) {
    const count = staffTouched(members.value, taken)
    ask(t('project.take_confirm', { count }), null, put)
    return Promise.resolve(null) // only asked
  }
  return actThenLoad(put)
}

function revoke(member: Member): void {
  const run = () => api.post(apiPath`${base.value}/members/${member.user.id}/revoke`)
  if (member.is_admin) {
    ask(t('project.revoke_admin_confirm'), String(member.user.telegram_id), run)
  } else {
    ask(t('project.revoke_staff_confirm'), null, run)
  }
}

// DM-235 (delivery 2a): the project changed by the Panel's owner, in a window
// -- its name always; its short name and repository while it has no server
// (said why when it has); the short name in small letters as it is typed;
// the repository on the window's whole width, an address of GitHub (the
// API's own rule, `app/github/names.py`); a refusal at its field, in the
// window. And deleted for good, archived too, while it has no server: the
// short name typed again; then the list of projects.
const router = useRouter()
const GITHUB =
  /^(?:git@github\.com:|https:\/\/github\.com\/|ssh:\/\/git@(?:ssh\.)?github\.com(?::\d+)?\/)[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+?(?:\.git)?\/?$/
const changing = ref(false)
const changed = reactive({ name: '', slug: '', repo: '' })
const at = reactive<{ name: string | null; slug: string | null; repo: string | null }>({
  name: null,
  slug: null,
  repo: null,
})
const changeError = ref<unknown>(null)
const locked = computed(() => project.value?.has_servers !== false)
const deleting = ref(false)
const typedSlug = ref('')
const deleteError = ref<unknown>(null)

function openChange(): void {
  if (!project.value) return
  changed.name = project.value.name
  changed.slug = project.value.slug
  changed.repo = project.value.repo
  at.name = at.slug = at.repo = null
  changeError.value = null
  changing.value = true
}

function lower(event: Event): void {
  changed.slug = (event.target as HTMLInputElement).value.toLowerCase()
}

// a refusal of the API at its field; other refusals over the fields
function sayAt(failure: unknown): void {
  const beside = failure instanceof ApiError ? failure.beside : {}
  const field = beside.field
  if (beside.code === 'slug-taken') {
    at.slug = t('project.slug_taken', { slug: changed.slug, holder: String(beside.taken_by) })
  } else if (beside.code === 'repo-not-github') {
    at.repo = t('project.repo_not_github')
  } else if (beside.code === 'project-has-servers' && (field === 'slug' || field === 'repo')) {
    at[field] = t('project.locked')
  } else if (beside.code === 'server-connecting') {
    changeError.value = new ApiError(0, 'conflict', t('project.server_connecting'), null)
  } else {
    changeError.value = failure
  }
}

async function saveChange(): Promise<boolean> {
  const now = project.value
  if (!now) return false
  at.name = at.slug = at.repo = null
  changeError.value = null
  const body: Record<string, string> = {}
  if (changed.name.trim() !== now.name) body.name = changed.name.trim()
  if (!locked.value && changed.slug !== now.slug) body.slug = changed.slug
  if (!locked.value && changed.repo.trim() !== now.repo) body.repo = changed.repo.trim()
  if (body.repo !== undefined && !GITHUB.test(body.repo)) {
    at.repo = t('project.repo_not_github')
    return false
  }
  if (Object.keys(body).length === 0) {
    changing.value = false
    return true
  }
  try {
    await api.request('PATCH', base.value, body)
  } catch (failure: unknown) {
    sayAt(failure)
    return false
  }
  changing.value = false
  await load()
  return true
}

function openDelete(): void {
  typedSlug.value = ''
  deleteError.value = null
  deleting.value = true
}

async function deleteProject(): Promise<boolean> {
  const now = project.value
  if (!now) return false
  deleteError.value = null
  try {
    await api.request('DELETE', base.value, { confirm: typedSlug.value })
  } catch (failure: unknown) {
    const beside = failure instanceof ApiError ? failure.beside : {}
    deleteError.value =
      beside.code === 'server-connecting'
        ? new ApiError(0, 'conflict', t('project.server_connecting'), null)
        : beside.code === 'project-has-servers'
          ? new ApiError(0, 'conflict', t('project.has_servers'), null)
          : failure
    return false
  }
  deleting.value = false
  await router.push({ name: 'projects' })
  return true
}

function archive(): void {
  if (project.value) {
    ask(t('project.archive_confirm'), project.value.slug, () =>
      api.post(apiPath`${base.value}/archive`),
    )
  }
}

async function appointAdmin(): Promise<boolean> {
  const ok = await actThenLoad(() =>
    api.post(apiPath`${base.value}/admins`, {
      user_id: appoint.userId,
      permissions: appoint.permissions,
    }),
  )
  if (ok) appointOpen.value = false
  return ok
}

async function createInvite(): Promise<boolean> {
  const ok = await act(async () => {
    const made = await api.post<{ token: string }>(apiPath`${base.value}/invites`, {
      permissions: invite.permissions,
      is_admin: superadmin.value && invite.isAdmin,
      ttl_hours: invite.ttlHours,
    })
    link.value = inviteLink(window.location.origin, made.token)
  })
  invites.value = givesPeople.value ? await api.get<Invite[]>(apiPath`${base.value}/invites`) : []
  return ok
}

function revokeInvite(item: Invite): void {
  ask(t('invites.revoke_confirm'), null, () =>
    api.post(apiPath`${base.value}/invites/${item.id}/revoke`),
  )
}

onMounted(() => {
  void load()
  void loadServers()
})

async function loadServers(): Promise<void> {
  try {
    const all = await api.get<FleetServer[]>('/api/v1/servers')
    servers.value = all.filter((server) => server.project.id === props.projectId)
  } catch {
    servers.value = null // the box says "no data"; the project's page stands
  }
}

// A permission as the canvas writes it: its title, its hint, its short name.
function perm(permission: string, part: 'title' | 'hint' | 'short'): string {
  const key = `w.perm.${permission}.${part}`
  return te(key) ? t(key) : permission
}

function rightsOf(member: Member): string {
  if (member.effective.length === 0) return t('project.only_sees')
  return member.effective.map((p) => perm(p, 'title').toLowerCase()).join(' · ')
}

// The repository as the canvas shows it: github.com/<owner>/<name>.
function repoShort(repo: string): string {
  return repo.replace(/^git@([^:]+):/, '$1/').replace(/\.git$/, '')
}
</script>

<template>
  <main class="wrap project">
    <p v-if="missing" class="note" data-test="not-found">{{ t('common.not_found') }}</p>
    <template v-else>
      <div class="crumb">
        <RouterLink :to="{ name: 'projects' }">{{ t('menu.projects') }}</RouterLink> /
        {{ project?.name ?? '' }}
      </div>
      <ApiErrorNote v-if="error" :error="error" />
      <ConfirmBox
        v-if="pending"
        :message="pending.message"
        :expected="pending.expected"
        :act="pending.run"
        @cancel="pending = null"
      />
      <div v-if="project" class="head">
        <h1 data-test="project-name">{{ project.name }}</h1>
        <span class="tag">{{ t(`projects.kind_${project.kind}`) }}</span>
        <span class="mu">{{ repoShort(project.repo) }}</span>
        <span v-if="project.archived_at" class="pill"><i></i>{{ t('projects.archived') }}</span>
        <span v-if="superadmin" class="head-acts">
          <button
            v-if="!project.archived_at"
            type="button"
            class="btn"
            data-test="project-change"
            @click="openChange"
          >
            {{ t('project.change') }}
          </button>
          <button
            v-if="project.has_servers === false"
            type="button"
            class="btn danger"
            data-test="project-delete"
            @click="openDelete"
          >
            {{ t('project.delete') }}
          </button>
          <button
            v-if="!project.archived_at"
            type="button"
            class="btn danger"
            data-test="archive"
            @click="archive"
          >
            {{ t('project.archive') }}
          </button>
        </span>
      </div>
      <ModalWindow
        v-if="changing && project"
        :title="t('project.change_title')"
        test-id="project-change-window"
        @close="changing = false"
      >
        <form data-test="project-change-form" @submit.prevent="saveChange">
          <div class="mb">
            <ApiErrorNote v-if="changeError" :error="changeError" />
            <div class="f">
              <label for="cname">{{ t('projects.name') }}</label>
              <input
                id="cname"
                v-model="changed.name"
                class="field"
                type="text"
                data-test="change-name"
              />
            </div>
            <p v-if="locked" class="hint-note" data-test="change-locked">
              {{ t('project.locked') }}
            </p>
            <div class="f">
              <label for="cslug">{{ t('projects.slug') }}</label>
              <input
                id="cslug"
                :value="changed.slug"
                class="field"
                type="text"
                :disabled="locked"
                :aria-invalid="at.slug ? 'true' : undefined"
                autocomplete="off"
                spellcheck="false"
                data-test="change-slug"
                @input="lower"
              />
              <small v-if="at.slug" class="bad" data-test="change-slug-error">{{ at.slug }}</small>
              <small v-else>{{ t('projects.slug_hint') }}</small>
            </div>
            <div class="f whole">
              <label for="crepo">{{ t('projects.repo') }}</label>
              <input
                id="crepo"
                v-model="changed.repo"
                class="field mono"
                type="text"
                :disabled="locked"
                :aria-invalid="at.repo ? 'true' : undefined"
                autocomplete="off"
                spellcheck="false"
                data-test="change-repo"
              />
              <small v-if="at.repo" class="bad" data-test="change-repo-error">{{ at.repo }}</small>
              <small v-else>{{ t('projects.repo_hint') }}</small>
            </div>
          </div>
          <div class="mf">
            <button type="button" class="btn" data-test="change-cancel" @click="changing = false">
              {{ t('common.cancel') }}
            </button>
            <LiveButton
              look="main"
              :act="saveChange"
              :disabled="!changed.name.trim()"
              test-id="change-save"
            >
              {{ t('common.save') }}
            </LiveButton>
          </div>
        </form>
      </ModalWindow>
      <ModalWindow
        v-if="deleting && project"
        :title="t('project.delete_title')"
        test-id="project-delete-window"
        @close="deleting = false"
      >
        <form data-test="project-delete-form" @submit.prevent="deleteProject">
          <div class="mb confirm">
            <ApiErrorNote v-if="deleteError" :error="deleteError" />
            <p>{{ t('project.delete_text', { name: project.name }) }}</p>
            <input
              v-model="typedSlug"
              class="field"
              :aria-label="t('projects.slug')"
              autocomplete="off"
              spellcheck="false"
              data-test="delete-slug"
            />
          </div>
          <div class="mf">
            <button type="button" class="btn" data-test="delete-cancel" @click="deleting = false">
              {{ t('common.cancel') }}
            </button>
            <LiveButton
              look="danger"
              :act="deleteProject"
              :disabled="typedSlug !== project.slug"
              test-id="delete-go"
            >
              {{ t('project.delete') }}
            </LiveButton>
          </div>
        </form>
      </ModalWindow>
      <p v-if="project && !hasAdmin" class="hint-note" data-test="no-admin">
        {{ t('project.no_admin') }}
      </p>

      <div class="cols top-align">
        <!-- DM-235: the servers and, under them, the repositories -->
        <div class="stack left">
          <section class="box">
            <h2>
              {{ t('menu.fleet') }}
              <RouterLink
                v-if="superadmin || held.includes('servers')"
                :to="{ name: 'add-server', params: { projectId } }"
                data-test="add-server"
                >{{ t('add_server.link') }}</RouterLink
              >
            </h2>
            <p v-if="servers === null" class="empty">{{ t('fleet.no_data') }}</p>
            <p v-else-if="servers.length === 0" class="empty">{{ t('project.no_servers') }}</p>
            <div v-for="server in servers ?? []" :key="server.id" class="row">
              <RouterLink class="n" :to="{ name: 'server', params: { serverId: server.id } }">{{
                server.name
              }}</RouterLink>
              <span class="tag">{{ t(`w.role.${server.role}`) }}</span>
              <span class="r"
                >{{
                  server.reasons.length === 0
                    ? t('w.state.ok').toLowerCase()
                    : t('w.state.attention').toLowerCase()
                }}
                · {{ t('fleet.machine').toLowerCase() }}
                {{ server.machine_version ?? t('fleet.no_data') }}</span
              >
            </div>
          </section>

          <section v-if="repos" class="box" data-test="repos">
            <h2>{{ t('repos.heading') }}</h2>
            <p class="mu">{{ t('repos.lead') }}</p>
            <div v-for="row in repos" :key="row.repo" class="row" :data-test="`repo-${row.repo}`">
              <span class="n mono repo-name">{{ row.repo }}</span>
              <span v-if="row.product" class="tag">{{ t('repos.product') }}</span>
              <button
                v-else-if="superadmin"
                type="button"
                class="btn danger repo-go"
                data-test="repo-remove"
                @click="removing = row.repo"
              >
                {{ t('repos.remove') }}
              </button>
            </div>
            <form v-if="superadmin" class="repo-add" data-test="repo-add" @submit.prevent="addRepo">
              <input
                v-model="newRepo"
                class="field mono"
                :placeholder="t('repos.placeholder')"
                :aria-label="t('repos.placeholder')"
                autocomplete="off"
                spellcheck="false"
                data-test="repo-new"
              />
              <button type="submit" class="btn" :disabled="!newRepo.trim()">
                {{ t('repos.add') }}
              </button>
            </form>
            <ModalWindow
              v-if="removing"
              :title="t('repos.remove_title', { repo: removing })"
              test-id="repo-remove-window"
              @close="removing = null"
            >
              <div class="mb">
                <p>{{ t('repos.remove_why') }}</p>
              </div>
              <div class="mf">
                <button
                  type="button"
                  class="btn"
                  data-test="repo-remove-cancel"
                  @click="removing = null"
                >
                  {{ t('common.cancel') }}
                </button>
                <LiveButton look="danger" :act="removeRepo" test-id="repo-remove-go">
                  {{ t('repos.remove') }}
                </LiveButton>
              </div>
            </ModalWindow>
          </section>
        </div>

        <section class="box">
          <h2>{{ t('project.members') }}</h2>
          <p v-if="members.length === 0" class="empty">{{ t('project.nobody') }}</p>
          <div v-if="superadmin" class="row" data-test="me-owner">
            <span class="av"></span>
            <div class="who">
              <span class="n">{{ t('people.you') }}</span>
              <span class="m">{{ t('people.owner') }} · {{ t('project.all_rights') }}</span>
            </div>
          </div>
          <div data-test="members">
            <div
              v-for="member in members"
              :key="member.user.id"
              class="row"
              :data-test="`member-${member.user.telegram_id}`"
            >
              <span class="av"></span>
              <div class="who">
                <span class="n">{{ personName(member.user) }}</span>
                <span class="m" data-test="effective"
                  ><template v-if="member.is_admin">{{ t('project.admin') }} · </template
                  >{{ rightsOf(member) }}</span
                >
              </div>
              <template v-if="mayChange(member, held, superadmin)">
                <button type="button" class="btn right" data-test="edit" @click="edit(member)">
                  {{ t('project.edit') }}
                </button>
                <button type="button" class="btn danger" data-test="revoke" @click="revoke(member)">
                  {{ t('project.revoke') }}
                </button>
              </template>
              <!-- changed by DM-323: a window in the middle of the screen -->
              <ModalWindow
                v-if="editing?.user.id === member.user.id"
                :title="personName(member.user)"
                test-id="editor-window"
                @close="editing = null"
              >
                <form data-test="editor" @submit.prevent="save(member)">
                  <div class="mb">
                    <div class="rights">
                      <label
                        v-for="permission in byCanvas(member.is_admin ? all : visible)"
                        :key="permission"
                        class="ch"
                        :class="{ danger: permission === 'destructive' }"
                        :data-test="`perm-${permission}`"
                      >
                        <input
                          type="checkbox"
                          :value="permission"
                          :checked="cell(member, permission).fixed || chosen.includes(permission)"
                          :disabled="cell(member, permission).fixed"
                          @change="
                            chosen = chosen.includes(permission)
                              ? chosen.filter((p) => p !== permission)
                              : [...chosen, permission]
                          "
                        />
                        <span
                          ><b>{{ perm(permission, 'title') }}</b
                          ><small>{{ perm(permission, 'hint') }}</small></span
                        >
                      </label>
                    </div>
                  </div>
                  <div class="mf">
                    <LiveButton look="main" :act="() => save(member)" test-id="save">
                      {{ t('common.save') }}
                    </LiveButton>
                    <button type="button" class="btn" @click="editing = null">
                      {{ t('common.cancel') }}
                    </button>
                  </div>
                </form>
              </ModalWindow>
            </div>
          </div>
        </section>
      </div>

      <section v-if="superadmin" class="box">
        <h2>{{ t('project.appoint') }}</h2>
        <!-- changed by DM-323: the form in a window; the page has its button -->
        <p class="mu">{{ t('project.appoint_lead') }}</p>
        <button type="button" class="btn" data-test="appoint-open" @click="appointOpen = true">
          {{ t('project.appoint_open') }}
        </button>
        <ModalWindow
          v-if="appointOpen"
          :title="t('project.appoint')"
          test-id="appoint-window"
          @close="appointOpen = false"
        >
          <form data-test="appoint" @submit.prevent="appointAdmin">
            <div class="mb">
              <div class="line">
                <select class="field" v-model="appoint.userId" data-test="appoint-person">
                  <option value="" disabled>{{ t('project.appoint_choose') }}</option>
                  <option v-for="user in strangers" :key="user.id" :value="user.id">
                    {{ personName(user) }} · {{ user.telegram_id }}
                  </option>
                </select>
              </div>
              <div class="rights">
                <label
                  v-for="permission in byCanvas(all)"
                  :key="permission"
                  class="ch"
                  :class="{ danger: permission === 'destructive' }"
                >
                  <input v-model="appoint.permissions" type="checkbox" :value="permission" />
                  <span
                    ><b>{{ perm(permission, 'title') }}</b
                    ><small>{{ perm(permission, 'hint') }}</small></span
                  >
                </label>
              </div>
            </div>
            <div class="mf">
              <LiveButton
                look="main"
                :act="appointAdmin"
                :disabled="!appoint.userId"
                test-id="appoint-submit"
              >
                {{ t('project.appoint') }}
              </LiveButton>
            </div>
          </form>
        </ModalWindow>
      </section>

      <section v-if="givesPeople" class="box" data-test="invites">
        <h2>{{ t('invites.heading') }}</h2>
        <!-- changed by DM-323: the form in a window; the page has its button -->
        <button type="button" class="btn" data-test="invite-open" @click="inviteOpen = true">
          {{ t('invites.open') }}
        </button>
        <ModalWindow
          v-if="inviteOpen"
          :title="t('invites.heading')"
          test-id="invite-window"
          @close="closeInvite"
        >
          <form data-test="invite-form" @submit.prevent="createInvite">
            <div class="mb">
              <p class="mu">{{ t('invites.lead') }}</p>
              <div class="rights">
                <label
                  v-for="permission in byCanvas(visible)"
                  :key="permission"
                  class="ch"
                  :class="{ danger: permission === 'destructive' }"
                  :data-test="`invite-perm-${permission}`"
                >
                  <input v-model="invite.permissions" type="checkbox" :value="permission" />
                  <span
                    ><b>{{ perm(permission, 'title') }}</b
                    ><small>{{ perm(permission, 'hint') }}</small></span
                  >
                </label>
                <label v-if="superadmin" class="ch" data-test="invite-admin">
                  <input v-model="invite.isAdmin" type="checkbox" />
                  <span
                    ><b>{{ t('invites.is_admin') }}</b
                    ><small>{{ t('invites.is_admin_hint') }}</small></span
                  >
                </label>
              </div>
              <div class="line">
                <label class="mu" for="ttl">{{ t('invites.ttl') }}</label>
                <select
                  id="ttl"
                  class="field"
                  v-model.number="invite.ttlHours"
                  data-test="invite-ttl"
                >
                  <option v-for="days in TTL_DAYS" :key="days" :value="days * 24">
                    {{ t(`invites.days_${days}`) }}
                  </option>
                </select>
              </div>
              <div v-if="link" class="link" data-test="invite-link">
                <code id="invite-link" data-test="invite-link-text">{{ link }}</code>
                <CopyButton
                  :text="link"
                  target="invite-link"
                  :label="t('invites.copy')"
                  test-id="invite-copy"
                />
                <small>{{ t('invites.link') }}</small>
              </div>
            </div>
            <div class="mf">
              <LiveButton look="main" :act="createInvite" test-id="invite-create">
                {{ t('invites.create') }}
              </LiveButton>
              <button type="button" class="btn" data-test="invite-close" @click="closeInvite">
                {{ t('common.close') }}
              </button>
            </div>
          </form>
        </ModalWindow>
        <div v-if="invites.length" class="invites">
          <div v-for="item in invites" :key="item.id" class="row" :data-test="`invite-${item.id}`">
            <span class="m"
              >{{
                item.permissions.map((p) => perm(p, 'short')).join(' · ') || t('project.only_sees')
              }}
              <template v-if="item.is_admin"> · {{ t('invites.is_admin') }}</template></span
            >
            <span class="pill r-pill" data-test="invite-state"
              ><i></i>{{ t(`invites.state_${inviteState(item, new Date())}`) }}</span
            >
            <button
              v-if="inviteState(item, new Date()) === 'active'"
              type="button"
              class="btn"
              data-test="invite-revoke"
              @click="revokeInvite(item)"
            >
              {{ t('invites.revoke') }}
            </button>
          </div>
        </div>
      </section>
    </template>
  </main>
</template>

<style scoped>
.top-align {
  align-items: flex-start;
}
.who {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1 1 200px;
}
.full {
  flex-basis: 100%;
  padding: 0;
}
.r-pill {
  margin-left: auto;
}
.invites {
  border-top: 1px solid var(--bd);
}
/* DM-235 (delivery 2a): the owner's buttons of the project, on the right */
.head-acts {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-left: auto;
}
/* DM-235: the left column -- the servers, the repositories under them */
.left {
  flex: 1 1 320px;
  min-width: 0;
}
.left > .box {
  flex: none;
}
.repo-name {
  overflow-wrap: anywhere;
  min-width: 0;
}
.repo-go {
  margin-left: auto;
}
.repo-add {
  display: flex;
  gap: 10px;
}
.repo-add .field {
  flex: 1;
  min-width: 0;
}
</style>
