<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import CopyValue from '../components/CopyValue.vue'
import { useRuntimeConfig } from '../config-key'
import LiveButton from '../components/LiveButton.vue'
import { useMeStore } from '../stores/me'

const { t, te } = useI18n()
const api = useApi()
const router = useRouter()
const store = useMeStore()
const { me, error } = storeToRefs(store)

// DM-249: the address an AI assistant connects to -- the Panel's API, the
// same origin this page asks, at /mcp; shown to who holds the right `mcp`
// (the superadmin holds it always).
const MCP_PATH = '/mcp'
const mcpAddress = useRuntimeConfig().apiOrigin + MCP_PATH
const mayMcp = computed(
  () => me.value !== null && (me.value.is_superadmin || me.value.panel_grants.includes('mcp')),
)

// A refused sign-out stays on the screen: the person is still signed in,
// the store is kept and the page stays (DM-212).
const logoutError = ref<unknown>(null)

async function logout(): Promise<boolean> {
  logoutError.value = null
  try {
    await api.post('/auth/logout')
  } catch (failure: unknown) {
    logoutError.value = failure
    return false
  }
  store.clear()
  await router.replace({ name: 'login' })
  return true
}

// The person (changed by DM-221: the mockup "Мой профиль" the owner approved):
// the name, the Telegram number, the Panel's owner; my projects with my rights
// in words; "sign out".
function rightsOf(permissions: string[]): string {
  if (permissions.length === 0) return t('project.only_sees')
  return permissions
    .map((p) => (te(`w.perm.${p}.title`) ? t(`w.perm.${p}.title`).toLowerCase() : p))
    .join(' · ')
}
</script>

<template>
  <main class="wrap me-page">
    <div class="head">
      <h1>{{ t('me.heading') }}</h1>
    </div>
    <ApiErrorNote v-if="error" :error="error" />
    <template v-else-if="me">
      <section class="box" data-test="me">
        <div class="row card-row">
          <span class="av big"></span>
          <div class="who">
            <span class="n big-name" data-test="name">{{
              me.user.first_name ?? me.user.username
            }}</span>
            <span class="m" data-test="telegram-id"
              >{{ t('me.telegram_id') }} {{ me.user.telegram_id }}</span
            >
          </div>
          <span v-if="me.is_superadmin" class="pill ok" data-test="superadmin"
            ><i></i>{{ t('me.superadmin') }}</span
          >
          <LiveButton class="right" :act="logout" test-id="logout">
            {{ t('me.logout') }}
          </LiveButton>
        </div>
      </section>
      <ApiErrorNote v-if="logoutError" :error="logoutError" />
      <section v-if="mayMcp" class="box mcp" data-test="mcp">
        <h2>{{ t('me.mcp.title') }}</h2>
        <p class="addr">
          <span class="m">{{ t('me.mcp.address') }}</span>
          <CopyValue :text="mcpAddress" :title="t('me.mcp.copy')" mono test-id="mcp-address" />
        </p>
        <ul class="ways">
          <li data-test="mcp-claude">{{ t('me.mcp.claude') }}</li>
          <li data-test="mcp-chatgpt">{{ t('me.mcp.chatgpt') }}</li>
        </ul>
        <p class="m" data-test="mcp-signin">{{ t('me.mcp.signin') }}</p>
      </section>
      <section class="box">
        <h2>
          {{ t('me.projects') }}
          <RouterLink :to="{ name: 'projects' }" data-test="projects-link">{{
            t('me.projects_link')
          }}</RouterLink>
        </h2>
        <div v-if="me.projects.length" data-test="projects">
          <div v-for="access in me.projects" :key="access.project.id" class="row">
            <RouterLink
              class="n"
              :to="{ name: 'project', params: { projectId: access.project.id } }"
              >{{ access.project.name }}</RouterLink
            >
            <span v-if="access.is_admin" class="tag">{{ t('me.admin') }}</span>
            <span class="m">{{ rightsOf(access.permissions) }}</span>
          </div>
        </div>
        <p v-else class="empty" data-test="no-projects">
          {{ t('me.no_projects', { id: me.user.telegram_id }) }}
        </p>
      </section>
    </template>
    <div v-else class="box" aria-busy="true">
      <p class="empty">{{ t('me.loading') }}</p>
    </div>
  </main>
</template>

<style scoped>
.me-page .card-row {
  padding: 4px 0;
  border-top: none;
}
.card-row :deep(.right) {
  margin-left: auto;
}
.who {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.big-name {
  font-size: 16px;
  font-weight: 600;
}
.hint {
  margin: 8px 0 0;
  font-size: 12px;
}
.mcp .addr {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  margin: 0 0 10px;
}
.mcp .ways {
  margin: 0 0 10px;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.mcp .m {
  color: var(--mu);
  font-size: 13px;
  margin: 0;
}
</style>
