<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { useMeStore } from '../stores/me'

// The menu of the Panel (DM-154), as the canvas' tabs (changed by DM-221):
// the servers, the projects, the superadmin's admins; the person -- the round
// mark at the right.
const { t } = useI18n()
const { me } = storeToRefs(useMeStore())
const route = useRoute()
// The tab a page belongs to: a server, its run and its passport are of the
// servers; a project and its new server -- of the projects.
const SECTION: Record<string, string> = {
  fleet: 'fleet',
  server: 'fleet',
  run: 'fleet',
  passport: 'fleet',
  projects: 'projects',
  project: 'projects',
  'add-server': 'projects',
  admins: 'admins',
  people: 'people',
}
const section = computed(() => SECTION[String(route.name ?? '')] ?? '')

// DM-235: on a phone the menu is one line that scrolls sideways -- the open
// section is brought into sight, the rest stays where it is
const nav = ref<HTMLElement | null>(null)
function showOpen(): void {
  const line = nav.value
  const open = line?.querySelector<HTMLElement>('a.on')
  if (!line || !open || line.scrollWidth <= line.clientWidth) return
  const end = open.offsetLeft + open.offsetWidth
  if (open.offsetLeft < line.scrollLeft) line.scrollLeft = open.offsetLeft
  else if (end > line.scrollLeft + line.clientWidth) line.scrollLeft = end - line.clientWidth
}
onMounted(showOpen)
watch([section, me], () => void nextTick(showOpen))
</script>

<template>
  <div class="menu">
    <nav ref="nav" class="nav" :aria-label="t('menu.sections')" data-test="menu">
      <RouterLink :class="{ on: section === 'fleet' }" :to="{ name: 'fleet' }">{{
        t('menu.fleet')
      }}</RouterLink>
      <RouterLink :class="{ on: section === 'projects' }" :to="{ name: 'projects' }">{{
        t('menu.projects')
      }}</RouterLink>
      <RouterLink :class="{ on: section === 'people' }" :to="{ name: 'people' }">{{
        t('menu.people')
      }}</RouterLink>
      <RouterLink
        v-if="me?.is_superadmin"
        :class="{ on: section === 'admins' }"
        :to="{ name: 'admins' }"
        data-test="menu-admins"
      >
        {{ t('menu.admins') }}
      </RouterLink>
    </nav>
    <RouterLink class="me" :to="{ name: 'me' }" :aria-label="t('menu.me')" data-test="menu-me" />
  </div>
</template>

<style scoped>
.menu {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 28px;
  min-width: 0;
}
</style>
