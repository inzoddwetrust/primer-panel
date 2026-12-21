<script setup lang="ts">
import PanelBackups from '../components/PanelBackups.vue'
import LiveButton from '../components/LiveButton.vue'
import ModalWindow from '../components/ModalWindow.vue'
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { storeToRefs } from 'pinia'
import { useApi } from '../api/client'
import type { Project } from '../access'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import { attentionOf, type FleetServer } from '../fleet'
import { useMeStore } from '../stores/me'

// The projects (DM-152), as the mockup "Проекты" the owner approved (changed
// by DM-221): a table -- the name, what it is, the repository, its servers
// and their state by the fleet (the list of projects has no servers; null --
// the fleet not read: those cells say no data); "New project" for the
// Panel's owner, its button inactive until every field is filled.
const { t } = useI18n()
const api = useApi()
const { me } = storeToRefs(useMeStore())
const projects = ref<Project[] | null>(null)
const servers = ref<FleetServer[] | null>(null)
const error = ref<unknown>(null)
const form = reactive({ slug: '', name: '', kind: 'product', repo: '' })
const filled = computed(() => form.slug !== '' && form.name !== '' && form.repo !== '')

async function load(): Promise<void> {
  try {
    projects.value = await api.get<Project[]>('/api/v1/projects')
  } catch (failure: unknown) {
    error.value = failure
  }
  try {
    servers.value = await api.get<FleetServer[]>('/api/v1/servers')
  } catch {
    servers.value = null
  }
}

const opened = ref(false)

async function create(): Promise<boolean> {
  error.value = null
  try {
    await api.post('/api/v1/projects', { ...form })
    Object.assign(form, { slug: '', name: '', kind: 'product', repo: '' })
    opened.value = false
    await load()
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  }
}

function mine(project: Project): FleetServer[] {
  return (servers.value ?? []).filter((server) => server.project.id === project.id)
}

function serversText(project: Project): string {
  if (servers.value === null) return t('fleet.no_data')
  const found = mine(project)
  if (found.length === 0) return t('projects.no_servers')
  return found.map((s) => `${s.name} · ${t(`w.role.${s.role}`)}`).join(', ')
}

function repoShort(repo: string): string {
  return repo.replace(/^git@([^:]+):/, '$1/').replace(/\.git$/, '')
}

onMounted(load)
</script>

<template>
  <main class="wrap projects">
    <div class="head">
      <h1>{{ t('projects.heading') }}</h1>
    </div>
    <ApiErrorNote v-if="error" :error="error" />
    <div v-if="projects === null && !error" class="cards" aria-busy="true">
      <div class="card"><div class="skeleton"></div></div>
    </div>
    <div v-else-if="projects && projects.length === 0" class="box">
      <p class="empty" data-test="no-projects">{{ t('projects.none') }}</p>
    </div>
    <div v-else-if="projects" class="tbl">
      <table data-test="projects">
        <thead>
          <tr>
            <th scope="col">{{ t('projects.project') }}</th>
            <th scope="col">{{ t('projects.kind') }}</th>
            <th scope="col">{{ t('projects.repo') }}</th>
            <th scope="col">{{ t('menu.fleet') }}</th>
            <th scope="col">{{ t('fleet.state') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="project in projects" :key="project.id">
            <td>
              <RouterLink class="nm" :to="{ name: 'project', params: { projectId: project.id } }">
                {{ project.name }}
              </RouterLink>
            </td>
            <td>{{ t(`projects.kind_${project.kind}`) }}</td>
            <td class="mu">{{ repoShort(project.repo) }}</td>
            <td :class="{ mu: mine(project).length === 0 }">{{ serversText(project) }}</td>
            <td>
              <span v-if="project.archived_at" class="pill"
                ><i></i>{{ t('projects.archived') }}</span
              >
              <!-- changed by DM-323: what needs attention, server by server, said;
                   an update of the machine alone is no reason -->
              <template v-else-if="mine(project).some((s) => attentionOf(s).length > 0)">
                <span class="pill warn"><i></i>{{ t('w.state.attention') }}</span>
                <div
                  v-for="server in mine(project).filter((s) => attentionOf(s).length > 0)"
                  :key="server.id"
                  class="mu small"
                  :data-test="`attention-${server.name}`"
                >
                  {{ server.name }}:
                  {{
                    attentionOf(server)
                      .map((reason) => t(`w.reason.${reason}`))
                      .join(', ')
                  }}
                </div>
              </template>
              <span v-else-if="mine(project).length" class="pill ok"
                ><i></i>{{ t('w.state.ok') }}</span
              >
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <!-- changed by DM-244, the customer's comfort: the form is closed until asked -->
    <div v-if="me?.is_superadmin && !opened" class="btns">
      <button type="button" class="btn" data-test="open-new-project" @click="opened = true">
        {{ t('projects.new') }}
      </button>
    </div>
    <!-- changed by DM-323: a window in the middle of the screen -->
    <ModalWindow
      v-if="me?.is_superadmin && opened"
      :title="t('projects.new')"
      test-id="new-project-window"
      @close="opened = false"
    >
      <form data-test="new-project" @submit.prevent="create">
        <div class="mb">
          <p class="mu">{{ t('projects.owner_only') }}</p>
          <div class="f">
            <label for="pname">{{ t('projects.name') }}</label>
            <input id="pname" v-model="form.name" class="field" type="text" data-test="name" />
            <small>{{ t('projects.name_hint') }}</small>
          </div>
          <div class="f">
            <label for="pslug">{{ t('projects.slug') }}</label>
            <input id="pslug" v-model="form.slug" class="field" type="text" data-test="slug" />
            <small>{{ t('projects.slug_hint') }}</small>
          </div>
          <div class="f">
            <label for="pkind">{{ t('projects.kind') }}</label>
            <select id="pkind" v-model="form.kind" class="field" data-test="kind">
              <option value="product">{{ t('projects.kind_product_long') }}</option>
              <option value="service">{{ t('projects.kind_service_long') }}</option>
            </select>
          </div>
          <div class="f">
            <label for="prepo">{{ t('projects.repo') }}</label>
            <input
              id="prepo"
              v-model="form.repo"
              class="field"
              type="text"
              data-test="repo"
              :placeholder="t('projects.repo_example')"
            />
            <small>{{ t('projects.repo_hint') }}</small>
          </div>
        </div>
        <div class="mf">
          <LiveButton look="main" :act="create" :disabled="!filled" test-id="create">
            {{ t('projects.create') }}
          </LiveButton>
          <button type="button" class="btn" data-test="close-new-project" @click="opened = false">
            {{ t('projects.close') }}
          </button>
        </div>
      </form>
    </ModalWindow>
    <!-- DM-228: the Panel's own backups, the owner's (beside the projects he makes) -->
    <PanelBackups v-if="me?.is_superadmin" />
  </main>
</template>

<style scoped>
.small {
  font-size: 14px;
  margin-top: 4px;
}
</style>
