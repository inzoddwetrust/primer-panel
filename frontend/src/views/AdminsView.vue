<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '../api/client'
import { apiPath } from '../api/paths'
import { cell, columnTargets, personName, staffTouched, type Member, type Project } from '../access'
import ApiErrorNote from '../components/ApiErrorNote.vue'
import ConfirmBox from '../components/ConfirmBox.vue'
import LiveButton from '../components/LiveButton.vue'
import McpGrants from '../components/McpGrants.vue'

// The superadmin's screen: every admin of every project × every permission
// of the API's list (gate DM-152, R2): the projects, then their people, all at
// once. A new permission is a column off in every row. A cell is on by what
// the admin may do; `people` of an admin is the API's, not a checkbox. "On
// for all" goes row by row, one request each, stopping at an error; each row
// is read back from the API.
interface Row {
  project: Project
  member: Member
  staff: Member[]
}

const { t, te } = useI18n()
const api = useApi()
const permissions = ref<string[]>([])
const rows = ref<Row[]>([])
const error = ref<unknown>(null)
const pending = ref<{ message: string; run: () => Promise<boolean> } | null>(null)

async function projectRows(project: Project): Promise<Row[]> {
  const members = await api.get<Member[]>(apiPath`/api/v1/projects/${project.id}/members`)
  const staff = members.filter((member) => !member.is_admin)
  return members.filter((member) => member.is_admin).map((member) => ({ project, member, staff }))
}

async function load(): Promise<void> {
  error.value = null
  try {
    const [list, projects] = await Promise.all([
      api.get<{ permissions: string[] }>('/api/v1/permissions'),
      api.get<Project[]>('/api/v1/projects'),
    ])
    permissions.value = list.permissions
    rows.value = (await Promise.all(projects.map(projectRows))).flat()
  } catch (failure: unknown) {
    error.value = failure
  }
}

async function put(row: Row, sent: string[]): Promise<void> {
  const base = apiPath`/api/v1/projects/${row.project.id}`
  await api.put(apiPath`${base}/members/${row.member.user.id}/permissions`, {
    permissions: sent,
  })
  const fresh = await projectRows(row.project)
  rows.value = rows.value.flatMap((each) =>
    each.project.id !== row.project.id
      ? [each]
      : each.member.user.id === row.member.user.id
        ? fresh.filter((r) => r.member.user.id === row.member.user.id)
        : [each],
  )
}

function toggle(row: Row, permission: string): void {
  const stored = row.member.permissions
  if (!stored.includes(permission)) {
    void run(() =>
      put(
        row,
        permissions.value.filter((p) => p === permission || stored.includes(p)),
      ),
    )
    return
  }
  const sent = stored.filter((p) => p !== permission)
  const count = staffTouched(row.staff, [permission])
  pending.value = {
    message: t('project.take_confirm', { count }),
    run: () => run(() => put(row, sent)),
  }
}

// A request; the box of a confirmation stays while it goes (its "yes" spins).
async function run(step: () => Promise<void>): Promise<boolean> {
  error.value = null
  try {
    await step()
    return true
  } catch (failure: unknown) {
    error.value = failure
    return false
  } finally {
    pending.value = null
  }
}

async function onForAll(permission: string): Promise<boolean> {
  error.value = null
  for (const target of columnTargets(rows.value, permission)) {
    const row = rows.value.find(
      (each) =>
        each.project.id === target.project.id && each.member.user.id === target.member.user.id,
    )
    if (!row) continue
    const stored = row.member.permissions
    try {
      await put(
        row,
        permissions.value.filter((p) => p === permission || stored.includes(p)),
      )
    } catch (failure: unknown) {
      error.value = failure
      return false
    }
  }
  return true
}

onMounted(load)

// The matrix (DM-152), as the mockup "Админы Панели" the owner approved
// (changed by DM-221): a permission's head is its word, "всем" under it; the
// legend of the words under the table.
function short(permission: string): string {
  return te(`w.perm.${permission}.short`) ? t(`w.perm.${permission}.short`) : permission
}
</script>

<template>
  <main class="wrap admins">
    <div class="head">
      <h1>{{ t('admins.heading') }}</h1>
      <span class="tag">{{ t('admins.owner_only') }}</span>
    </div>
    <p class="lead">{{ t('admins.lead') }}</p>
    <ApiErrorNote v-if="error" :error="error" />
    <ConfirmBox
      v-if="pending"
      :message="pending.message"
      :act="pending.run"
      @cancel="pending = null"
    />
    <div v-if="rows.length === 0" class="box">
      <p class="empty" data-test="no-admins">{{ t('admins.none') }}</p>
    </div>
    <div v-else class="tbl matrix">
      <table data-test="matrix">
        <thead>
          <tr>
            <th scope="col">{{ t('admins.project') }}</th>
            <th scope="col" class="l">{{ t('admins.person') }}</th>
            <th
              v-for="permission in permissions"
              :key="permission"
              scope="col"
              :data-test="`col-${permission}`"
            >
              {{ short(permission) }}<br />
              <LiveButton
                plain
                class="all"
                :act="() => onForAll(permission)"
                :test-id="`all-${permission}`"
              >
                {{ t('admins.all_on') }}
              </LiveButton>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="`${row.project.id}-${row.member.user.id}`"
            :data-test="`row-${row.project.slug}-${row.member.user.telegram_id}`"
          >
            <td>
              <RouterLink
                class="nm"
                :to="{ name: 'project', params: { projectId: row.project.id } }"
                >{{ row.project.name }}</RouterLink
              >
            </td>
            <td class="l">
              <div class="n">{{ personName(row.member.user) }}</div>
              <div class="m">{{ t('people.admin') }}</div>
            </td>
            <td v-for="permission in permissions" :key="permission">
              <input
                type="checkbox"
                :aria-label="short(permission)"
                :data-test="`cell-${permission}`"
                :checked="cell(row.member, permission).on"
                :disabled="cell(row.member, permission).fixed"
                @change="toggle(row, permission)"
              />
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="legend">
      <span v-for="permission in permissions" :key="permission"
        ><b>{{ short(permission) }}</b> —
        {{ te(`w.perm.${permission}.hint`) ? t(`w.perm.${permission}.hint`) : '' }}</span
      >
    </div>
    <!-- DM-249: who may connect an AI assistant to the Panel -->
    <McpGrants />
  </main>
</template>
