import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createWebHistory } from 'vue-router'
import '@fontsource/inter/400.css'
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import './assets/fonts/inter-marks.css'
import './theme.css'
import './panel.css'
import App from './App.vue'
import { API_CLIENT, createApiClient } from './api/client'
import { loadConfig } from './config'
import { RUNTIME_CONFIG } from './config-key'
import { createPanelI18n } from './i18n'
import { createPanelRouter, guard } from './router'
import { STREAM } from './run'
import { useMeStore } from './stores/me'

// The page starts from /config.json: the API's origin (./config). When it
// cannot be read the page shows the error. The language is the person's
// (./texts): chosen before, the browser's, or English.
export async function start(): Promise<void> {
  const i18n = createPanelI18n()
  document.documentElement.lang = i18n.global.locale.value
  try {
    const config = await loadConfig()
    document.title = i18n.global.t('title')
    const pinia = createPinia()
    const router = createPanelRouter(createWebHistory())
    const app = createApp(App, { error: null })
    app.use(pinia).use(i18n)
    const me = useMeStore(pinia)
    // A 401 anywhere: the person is dropped and the sign-in shown (gate R4).
    const api = createApiClient({
      origin: config.apiOrigin,
      onUnauthorized: () => {
        me.clear()
        void router.replace({ name: 'login' })
      },
    })
    router.beforeEach(
      guard(
        () => me.load(api),
        () => me.me?.is_superadmin === true,
      ),
    )
    // A run's stream, with the session's cookie (DM-156)
    const stream = (url: string) => new EventSource(url, { withCredentials: true })
    app.provide(API_CLIENT, api).provide(RUNTIME_CONFIG, config).provide(STREAM, stream).use(router)
    app.mount('#app')
  } catch (error: unknown) {
    const message = error instanceof Error ? error.message : String(error)
    createApp(App, { error: message }).use(i18n).mount('#app')
  }
}

void start()
