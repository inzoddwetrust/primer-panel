<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import LiveButton from '../components/LiveButton.vue'
import { useRuntimeConfig } from '../config-key'
import { useMeStore } from '../stores/me'
import { BUILT_IN } from '../texts'

const { t, te, locale } = useI18n()
const config = useRuntimeConfig()
const api = useApi()
const router = useRouter()
const store = useMeStore()
const { me, error } = storeToRefs(store)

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

// The interface's language (DM-229, the owner's word: the person chooses, the
// choice is kept and follows them): the instance's languages, each named in
// itself; pressed -- kept by the API, and the page changes at once.
const languages = config.languages.filter((code) => code in BUILT_IN)
const languageError = ref<unknown>(null)
function nameOf(code: string): string {
  return BUILT_IN[code]?.language.name ?? code
}
async function choose(code: string): Promise<boolean> {
  languageError.value = null
  try {
    const answer = await api.request<{ language: string | null }>('PATCH', '/api/v1/me', {
      language: code,
    })
    if (me.value) me.value = { ...me.value, language: answer.language }
    locale.value = code
    document.documentElement.lang = code
    return true
  } catch (failure: unknown) {
    languageError.value = failure
    return false
  }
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
      <section class="box" data-test="language">
        <h2>{{ t('me.language') }}</h2>
        <div class="grp">
          <div class="btns" role="group" :aria-label="t('me.language')">
            <LiveButton
              v-for="code in languages"
              :key="code"
              :act="() => choose(code)"
              :look="code === locale ? 'main' : undefined"
              :test-id="`language-${code}`"
              >{{ nameOf(code) }}</LiveButton
            >
          </div>
          <p class="mu hint">{{ t('me.language_hint') }}</p>
          <ApiErrorNote v-if="languageError" :error="languageError" />
        </div>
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
.hint {
  margin: 8px 0 0;
  font-size: 12px;
}
</style>
