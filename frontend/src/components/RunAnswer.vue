<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { StepFact } from '../run'

// What a run of a button answers, on the run's page, from the facts of its
// steps (DM-312; the machine's DM-309 puts the answer there): the lines a
// search of the logs found -- time, whose container, the line; the last lines
// of a container; the whole output of a product's command; the keys looked
// at. Every line as the box wrote it: text, never markup.
const props = defineProps<{ steps: StepFact[] }>()
const { t } = useI18n()

interface Found {
  time: string
  where: string
  line: string
}

function rows(value: unknown, where: (row: Record<string, unknown>) => string): Found[] {
  if (!Array.isArray(value)) return []
  return value
    .filter((row): row is Record<string, unknown> => typeof row === 'object' && row !== null)
    .map((row) => ({
      time: String(row['time'] ?? ''),
      where: where(row),
      line: String(row['line'] ?? ''),
    }))
}

function fact(name: string): Record<string, unknown> | null {
  return props.steps.find((step) => step.name === name)?.verify ?? null
}

const found = computed(() => {
  const f = fact('logs_find')
  if (f === null) return null
  // changed by DM-325 (the pin v0.1.28, the machine's DM-322): the pattern,
  // and the containers named that the box does not run
  return {
    text: String(f['pattern'] ?? ''),
    missing: Array.isArray(f['missing']) ? (f['missing'] as unknown[]).map(String) : [],
    truncated: f['truncated'] === true,
    rows: rows(
      f['lines'],
      (row) => `${String(row['stack'] ?? '')} · ${String(row['service'] ?? '')}`,
    ),
  }
})
const tail = computed(() => {
  const f = fact('logs_tail')
  if (f === null) return null
  return {
    name: `${String(f['entry'] ?? '')} · ${String(f['service'] ?? '')}`,
    rows: rows(f['lines'], () => ''),
  }
})
const output = computed(() => {
  const f = fact('project_verb')
  if (f === null || !Array.isArray(f['output'])) return null
  return { verb: String(f['verb'] ?? ''), text: (f['output'] as unknown[]).map(String).join('\n') }
})
const keys = computed(() => {
  const f = fact('key_check')
  if (f === null || !Array.isArray(f['repos'])) return null
  return (f['repos'] as unknown[])
    .filter((row): row is Record<string, unknown> => typeof row === 'object' && row !== null)
    .map((row) => ({ repo: String(row['repo'] ?? ''), access: row['access'] === true }))
})
</script>

<template>
  <section v-if="found" class="box answer" data-test="logs-found">
    <h2>{{ t('logs.found.title', { text: found.text }) }}</h2>
    <p v-if="found.rows.length === 0" class="empty" data-test="logs-none">
      {{ t('logs.found.none', { text: found.text }) }}
    </p>
    <table v-else class="lines">
      <tbody>
        <tr v-for="(row, i) in found.rows" :key="i" data-test="logs-row">
          <td class="mono mu when">{{ row.time }}</td>
          <td class="mono where" data-test="logs-where">{{ row.where }}</td>
          <td class="mono line" data-test="logs-line">{{ row.line }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="found.missing.length" class="note warn" data-test="logs-missing">
      {{ t('logs.found.missing', { list: found.missing.join(', ') }) }}
    </p>
    <p v-if="found.truncated" class="note warn" data-test="logs-more">
      {{ t('logs.found.more', { n: found.rows.length }) }}
    </p>
  </section>
  <section v-if="tail" class="box answer" data-test="logs-tail">
    <h2>{{ t('logs.tail.title', { name: tail.name }) }}</h2>
    <p v-if="tail.rows.length === 0" class="empty">{{ t('logs.tail.none') }}</p>
    <table v-else class="lines">
      <tbody>
        <tr v-for="(row, i) in tail.rows" :key="i" data-test="tail-row">
          <td class="mono mu when">{{ row.time }}</td>
          <td class="mono line" data-test="tail-line">{{ row.line }}</td>
        </tr>
      </tbody>
    </table>
  </section>
  <section v-if="output" class="box answer" data-test="verb-output">
    <h2>{{ t('run.output.title', { verb: output.verb }) }}</h2>
    <pre class="out" data-test="verb-output-text">{{ output.text }}</pre>
  </section>
  <section v-if="keys" class="box answer" data-test="keys-checked">
    <h2>{{ t('key.checked.title') }}</h2>
    <ul class="keys">
      <li v-for="row in keys" :key="row.repo" data-test="key-row">
        <span class="cdot" :class="row.access ? 'ok' : 'bad'"></span>
        <code class="mono">{{ row.repo }}</code>
        <span class="mu">{{ row.access ? t('key.checked.ok') : t('key.checked.no') }}</span>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.answer {
  padding: 12px 14px;
}
.lines {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
}
.lines td {
  padding: 2px 8px 2px 0;
  vertical-align: top;
}
.when,
.where {
  white-space: nowrap;
}
.line {
  white-space: pre-wrap;
  word-break: break-all;
}
.out {
  margin: 0;
  max-height: none;
  overflow-x: auto;
  white-space: pre-wrap;
}
.keys {
  list-style: none;
  margin: 0;
  padding: 0;
}
.keys li {
  display: flex;
  gap: 8px;
  align-items: center;
}
</style>
