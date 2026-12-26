<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import { enterIn, typedIn } from '../secretValue'

// The secrets of a passport (DM-244, the owner's word): every key of its
// `asked` is typed here -- whatever the file writes there (SECRET by
// agreement) is never taken; the values go to the encrypted passport at once
// (changed by DM-310: and are shown on the passport's page, in the open). Changed by DM-244, the customer's
// comfort: the fields are plain text while typed -- no masking. A secret the server has already (on a
// replacement) is said known and not asked.
// Changed by DM-310 (the dispatcher's word 14.12): a secret outlives its
// server and stays the project's -- each asked here is offered from the
// project's servers, those of the same role first, a deleted one said so;
// "Use" types its value in.

const props = defineProps<{
  secrets: string[]
  known?: string[]
  modelValue: Record<string, string>
  // DM-310: the project whose secrets are offered, and the role of the server
  project?: string
  role?: string | null
}>()
const emit = defineEmits<{ 'update:modelValue': [value: Record<string, string>] }>()
const { t } = useI18n()
const api = useApi()

interface Offered {
  path: string
  value: string
  server: string
  role: string | null
  deleted: boolean
}
const offered = ref<Offered[]>([])

async function loadOffered(): Promise<void> {
  offered.value = []
  if (!props.project || props.secrets.length === 0) return
  try {
    offered.value = await api.get<Offered[]>(apiPath`/api/v1/projects/${props.project}/secrets`)
  } catch {
    // nothing offered -- the secrets are typed as before
  }
}
watch(
  () => [props.project, props.secrets.join(' ')],
  () => void loadOffered(),
  { immediate: true },
)

// The offers of a secret: of the same role first, the deleted servers last.
function offersOf(path: string): Offered[] {
  const rank = (o: Offered) => (o.deleted ? 2 : o.role === props.role ? 0 : 1)
  return offered.value
    .filter((o) => o.path === path)
    .sort((a, b) => rank(a) - rank(b) || a.server.localeCompare(b.server))
}

function whose(offer: Offered): string {
  const role =
    offer.deleted || offer.role === null ? t('secrets.deleted') : t(`w.role.${offer.role}`)
  return t('secrets.from', { server: offer.server, role })
}

const left = computed(() => props.secrets.filter((path) => !props.modelValue[path]).length)

function set(path: string, value: string): void {
  emit('update:modelValue', { ...props.modelValue, [path]: value })
}

function stackOf(path: string): string {
  return path.split('.')[0] ?? ''
}
</script>

<template>
  <section class="secrets" data-test="secrets">
    <b>{{ t('secrets.title') }}</b>
    <p class="mu small">{{ t('secrets.hint') }}</p>
    <div v-for="path in known ?? []" :key="'k' + path" class="row-s" :data-test="`known-${path}`">
      <code>{{ path }}</code>
      <span class="mu">{{ t('secrets.known') }}</span>
    </div>
    <label v-for="path in secrets" :key="path" class="row-s" :data-test="`ask-${path}`">
      <span class="name">
        <code>{{ path }}</code>
        <span class="mu small">{{ t('secrets.of', { stack: stackOf(path) }) }}</span>
      </span>
      <!-- DM-235: one line that grows -- a key keeps its lines -->
      <textarea
        class="secret-value"
        rows="1"
        autocomplete="off"
        spellcheck="false"
        :aria-label="path"
        :value="modelValue[path] ?? ''"
        @input="set(path, typedIn($event))"
        @keydown.enter="enterIn"
      ></textarea>
      <span
        v-for="offer in offersOf(path)"
        :key="`${offer.server}:${offer.deleted}`"
        class="offer"
        :data-test="`offer-${path}`"
      >
        <span class="mu small">{{ t('secrets.offered') }}: {{ whose(offer) }}</span>
        <button
          type="button"
          class="btn"
          :data-test="`use-${path}`"
          @click.prevent="set(path, offer.value)"
        >
          {{ t('secrets.use') }}
        </button>
      </span>
    </label>
    <p v-if="secrets.length" class="mu" data-test="secrets-left">
      {{ t('secrets.left', { n: left }) }}
    </p>
  </section>
</template>

<style scoped>
.secrets {
  display: flex;
  flex-direction: column;
  gap: 8px;
  border: 1px solid var(--bd);
  border-radius: 8px;
  padding: 12px 14px;
  margin-top: 12px;
}
.row-s {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.row-s .name {
  display: flex;
  flex-direction: column;
  flex: 1 1 240px;
  min-width: 0;
}
.row-s textarea {
  flex: 1 1 220px;
  font: inherit;
  color: var(--hi);
  background: var(--sf);
  border: 1px solid var(--bd);
  border-radius: 8px;
  padding: 6px 10px;
}
.small {
  font-size: 12px;
}
.offer {
  flex: 1 1 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
