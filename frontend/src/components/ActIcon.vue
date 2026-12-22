<script setup lang="ts">
// The mark of a row's button (the owner's word 22.12: marks, not words, on
// the buttons of a row): by the machine's verb the button runs -- restart,
// stop, start, the last lines of the log (`logs-tail`). A verb with no mark of its own
// (a command the server's data names) has the common one; the button's word
// stays its `title` and its name for a screen reader.
defineProps<{ verb: string }>()
</script>

<template>
  <svg
    width="14"
    height="14"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="2"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    :data-icon="verb"
  >
    <template v-if="verb === 'restart'">
      <path d="M21 12a9 9 0 1 1-2.64-6.36"></path>
      <path d="M21 3v6h-6"></path>
    </template>
    <rect v-else-if="verb === 'stop'" x="6" y="6" width="12" height="12" rx="1.5"></rect>
    <path v-else-if="verb === 'start'" d="M7 4.5v15l12-7.5z"></path>
    <template v-else-if="verb.startsWith('logs')">
      <path d="M4 6h16"></path>
      <path d="M4 12h16"></path>
      <path d="M4 18h10"></path>
    </template>
    <template v-else>
      <path d="M5 7l5 5-5 5"></path>
      <path d="M12 17h7"></path>
    </template>
  </svg>
</template>
