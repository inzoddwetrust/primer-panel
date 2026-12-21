<script setup lang="ts">
import CopyButton from '../components/CopyButton.vue'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useRuntimeConfig } from '../config-key'
import { parseRefusal, startUrl } from '../login'

// The sign-in (DM-151), as the canvas' board "Вход" (changed by DM-221):
// the usual way on the left; when the sign-in came back refused -- the
// reason on the right, and the person's Telegram number to send to the
// admin, with "copy". The page has no tabs: nobody is signed in here.
const route = useRoute()
const { t } = useI18n()
const config = useRuntimeConfig()

const invite = computed(() => {
  const value = route.query.invite
  return typeof value === 'string' && value !== '' ? value : null
})
const href = computed(() => startUrl(config.apiOrigin, invite.value))
const refusal = computed(() => parseRefusal(route.hash))
</script>

<template>
  <main class="login">
    <div class="pair">
      <section class="card">
        <span class="label">{{ t('login.usual') }}</span>
        <h1 data-test="login-heading">{{ t('login.heading') }}</h1>
        <p>{{ t('login.lead') }}</p>
        <p v-if="invite" class="hint" data-test="invite-note">{{ t('login.invite') }}</p>
        <a class="go" :href="href" data-test="login-button">{{ t('login.button') }}</a>
      </section>
      <section v-if="refusal" class="card" role="alert" data-test="refusal">
        <span class="label">{{
          refusal.reason === 'stranger' ? t('login.no_access_label') : t('login.refused_label')
        }}</span>
        <h2>
          {{ refusal.reason === 'stranger' ? t('login.no_access') : t('login.refused') }}
        </h2>
        <p v-if="refusal.reason" data-test="refusal-text">{{ t(`refusal.${refusal.reason}`) }}</p>
        <p v-else data-test="refusal-text">{{ t('refusal.unknown') }} {{ refusal.given }}</p>
        <div v-if="refusal.telegramId" class="id">
          <span data-test="telegram-id"
            >{{ t('refusal.your_id') }} <code id="telegram-id">{{ refusal.telegramId }}</code></span
          >
          <CopyButton
            class="push"
            :text="refusal.telegramId"
            target="telegram-id"
            :label="t('login.copy')"
            test-id="copy-id"
          />
        </div>
        <p class="hint">{{ t('login.in_telegram') }}</p>
        <a class="other" :href="href">{{ t('login.other') }}</a>
      </section>
    </div>
  </main>
</template>

<style scoped>
/* Colors and fonts come only from the theme's custom properties
   (src/theme.css): no literal here. */
.login {
  min-height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 32px 24px 72px;
  box-sizing: border-box;
}
.pair {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  justify-content: center;
  width: 100%;
}
.card {
  flex: 0 1 360px;
  min-width: 0;
  flex-basis: 440px;
  border-radius: 20px;
  background: var(--sf);
  padding: 32px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  box-sizing: border-box;
}
.card h1,
.card h2 {
  margin: 0;
  font-size: 26px;
  font-weight: 700;
  color: var(--hi);
}
.card p {
  margin: 0;
  font-size: 16px;
  color: var(--light);
  line-height: 1.5;
}
.label {
  color: var(--mu);
  font-size: 14px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.go,
.other {
  font: inherit;
  font-size: 17px;
  font-weight: 600;
  min-height: 56px;
  border-radius: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  text-decoration: none;
}
.go {
  border: 1px solid var(--main);
  background: var(--main);
  color: var(--on-main);
}
.login .other {
  border: 1px solid var(--bd2);
  background: var(--sf);
  color: var(--hi);
}
.login .go:hover,
.login .other:hover {
  text-decoration: none;
}
.login .go {
  color: var(--on-main);
}
.id {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 12px;
  background: var(--sf2);
}
.id code {
  font: 14px var(--mono);
  color: var(--hi);
}
.push {
  margin-left: auto;
}
.id :deep(button) {
  font: inherit;
  font-size: 14px;
  padding: 4px 10px;
  border-radius: 12px;
  border: 1px solid var(--bd2);
  background: var(--sf);
  color: var(--hi);
  cursor: pointer;
}
.hint {
  font-size: 14px;
  color: var(--mu);
  line-height: 1.5;
}
</style>
