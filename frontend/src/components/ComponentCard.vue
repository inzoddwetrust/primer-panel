<script setup lang="ts">
// A card of the server's page (DM-328, the owner's word 20.12: "the variables
// are changed rarely, but often while setting up"): its line always in sight
// -- the component, its version, its state, its update -- and its body folded
// or open by a click. Open, it stays open between visits (this browser keeps
// it, per server and card); a browser that keeps nothing folds it again.
import { inject, onMounted, ref } from 'vue'
import { CARD_OPENED } from '../passportEdit'
import { cardKey, forget, remember, remembered } from '../remembered'

const props = defineProps<{ serverId: string; card: string; testId: string }>()
const key = cardKey(props.serverId, props.card)
const open = ref(remembered(key) === 'open')
const opened = inject(CARD_OPENED, () => undefined)
onMounted(() => {
  if (open.value) opened()
})

function toggle(): void {
  open.value = !open.value
  if (open.value) {
    remember(key, 'open')
    opened()
  } else forget(key)
}
</script>

<template>
  <div class="comp card" :class="{ open }" :data-test="testId">
    <div class="card-line">
      <button
        type="button"
        class="fold"
        :aria-expanded="open"
        :data-test="`fold-${card}`"
        @click="toggle"
      >
        {{ open ? '▾' : '▸' }}
      </button>
      <slot name="line" />
    </div>
    <div v-show="open" class="card-body" :data-test="`body-${card}`">
      <slot />
    </div>
  </div>
</template>

<style scoped>
.card-line {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}
.card-line > :deep(*:nth-child(2)) {
  flex: 1;
}
.fold {
  border: 0;
  background: none;
  cursor: pointer;
  color: var(--mu);
  font-size: 13px;
  padding: 2px 4px;
}
.card-body {
  padding-left: 22px;
}
</style>
