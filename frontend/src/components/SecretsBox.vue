<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

// The secrets of a passport (DM-244, the owner's word): every key of its
// `asked` is typed here -- whatever the file writes there (SECRET by
// agreement) is never taken; the values go to the encrypted passport at once
// and are never shown again once kept. Changed by DM-244, the customer's
// comfort: the fields are plain text while typed -- no masking. A secret the server has already (on a
// replacement) is said known and not asked.

const props = defineProps<{
  secrets: string[]
  known?: string[]
  modelValue: Record<string, string>
}>()
const emit = defineEmits<{ 'update:modelValue': [value: Record<string, string>] }>()
const { t } = useI18n()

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
      <input
        type="text"
        autocomplete="off"
        spellcheck="false"
        :aria-label="path"
        :value="modelValue[path] ?? ''"
        @input="set(path, ($event.target as HTMLInputElement).value)"
      />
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
.row-s input {
  flex: 1 1 220px;
  font: inherit;
  color: var(--hi);
  background: var(--sf);
  border: 1px solid var(--bd);
  border-radius: 6px;
  padding: 6px 10px;
}
.small {
  font-size: 12px;
}
</style>
