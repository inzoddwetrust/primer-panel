<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import { useMeStore } from '../stores/me'

const { t, te } = useI18n()
const api = useApi()
const router = useRouter()
const store = useMeStore()
const { me, error } = storeToRefs(store)

// A refused sign-out stays on the screen: the person is still signed in,
// the store is kept and the page stays (DM-212).
const logoutError = ref<unknown>(null)

async function logout(): Promise<void> {
  logoutError.value = null
  try {
    await api.post('/auth/logout')
  } catch (failure: unknown) {
    logoutError.value = failure
    return
  }
  store.clear()
  await router.replace({ name: 'login' })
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
          <button type="button" class="btn right" data-test="logout" @click="logout">
            {{ t('me.logout') }}
          </button>
        </div>
      </section>
      <ApiErrorNote v-if="logoutError" :error="logoutError" />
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
.card-row {
  padding: 18px 16px;
}
.who {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.big-name {
  font-size: 16px;
}
</style>
