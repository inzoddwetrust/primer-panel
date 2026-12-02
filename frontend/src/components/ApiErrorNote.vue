<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, ApiNetworkError } from '../api/client'
import { PathSegmentError } from '../api/paths'

// An error of the API as a person reads it (changed by DM-221): one phrase by
// its class -- never the API's own words on the first plan; the class, the
// message and the request's id under "Technical details". An error the page
// made itself (status 0: a field not filled) is its own phrase already. A
// request that never reached the API, no answer, an address not of the
// Panel's form (DM-210) -- each its phrase.
const props = defineProps<{ error: unknown }>()
const { t, te } = useI18n()

const phrase = computed(() => {
  const error = props.error
  if (error instanceof ApiError) {
    if (error.status === 0) return error.message
    // DM-244 fix: sops' own words say why -- they hold no secret of a file
    if (error.errorClass === 'encryption') return t('w.error.encryption', { said: error.message })
    const key = `w.error.${error.errorClass}`
    return te(key) ? t(key) : t('w.error.other')
  }
  if (error instanceof ApiNetworkError) return t('w.error.network')
  if (error instanceof PathSegmentError) return t('w.error.path')
  return t('w.error.timeout')
})
</script>

<template>
  <section role="alert" class="note" data-test="api-error">
    <span data-test="error-phrase">{{ phrase }}</span>
    <details v-if="error instanceof ApiError && error.status !== 0">
      <summary>{{ t('w.error.details') }}</summary>
      <pre><code data-test="error-class">{{ error.errorClass }}</code>: <span data-test="error-message">{{ error.message }}</span><template v-if="error.requestId">
{{ t('w.error.request') }} {{ error.requestId }}</template></pre>
    </details>
    <span v-else-if="error instanceof PathSegmentError" data-test="error-path" hidden></span>
  </section>
</template>
