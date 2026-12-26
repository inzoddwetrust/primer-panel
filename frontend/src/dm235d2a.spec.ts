import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ProjectView from './views/ProjectView.vue'
import type { Me } from './stores/me'
import { page } from './testing'
import { BUILT_IN } from './texts'

// DM-235, delivery 2a, items 1-2 (the owner's pictures, 26.12): the project
// changed by the Panel's owner in a window -- its name always; its short name
// and repository while it has no server, said why when it has; the short
// name in small letters as typed; the repository on the window's whole width,
// an address of GitHub; a refusal at its field, in the window. And deleted
// for good, archived too, while it has no server -- its short name typed
// again; then the list of projects. The project's admin sees neither.
const en = BUILT_IN.en
const OWNER = {
  user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
} as unknown as Me
const ADMIN = { ...OWNER, is_superadmin: false } as unknown as Me
const BASE = '/api/v1/projects/pa'

function project(over: Record<string, unknown> = {}) {
  return {
    id: 'pa',
    slug: 'orbit',
    name: 'Orbit',
    kind: 'product',
    repo: 'git@github.com:example-org/orbit.git',
    archived_at: null,
    has_servers: false,
    ...over,
  }
}

function answers(found: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  return {
    [`GET ${BASE}`]: found,
    [`GET ${BASE}/members`]: [],
    [`GET ${BASE}/invites`]: [],
    'GET /api/v1/permissions': [],
    'GET /api/v1/users': [],
    'GET /api/v1/servers?project_id=pa': [],
    [`GET ${BASE}/repos`]: [],
    ...extra,
  }
}

const refusal = (status: number, beside: Record<string, unknown>) => () =>
  new Response(JSON.stringify({ error: { class: 'conflict', message: 'refused' }, ...beside }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

async function opened(found: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  const shown = await page(
    ProjectView,
    { projectId: 'pa' },
    OWNER,
    answers(found, extra),
    '/projects/pa',
  )
  await shown.wrapper.get('[data-test="project-change"]').trigger('click')
  return shown
}

describe('DM-235, delivery 2a: the project changed and deleted', () => {
  it('test_probe_DM_235_the_project_window_says_why', async () => {
    // servers: the short name and the repository closed, said why; the name
    // goes alone; no "Delete"
    const held = await opened(project({ has_servers: true }), {
      [`PATCH ${BASE}`]: project({ name: 'Orbit 2', has_servers: true }),
    })
    expect(held.wrapper.find('[data-test="project-delete"]').exists()).toBe(false)
    expect(held.wrapper.get('[data-test="change-locked"]').text()).toBe(en.project.locked)
    expect(held.wrapper.get('[data-test="change-slug"]').attributes('disabled')).toBeDefined()
    expect(held.wrapper.get('[data-test="change-repo"]').attributes('disabled')).toBeDefined()
    await held.wrapper.get('[data-test="change-name"]').setValue('Orbit 2')
    await held.wrapper.get('[data-test="change-save"]').trigger('click')
    await flushPromises()
    expect(held.asked.filter((a) => a.method === 'PATCH')).toEqual([
      { method: 'PATCH', path: BASE, body: { name: 'Orbit 2' } },
    ])
    // no server: open; the short name in small letters; the repository on the
    // whole width; not GitHub's -- said at its field, nothing sent
    const open = await opened(project(), {
      [`PATCH ${BASE}`]: refusal(409, { code: 'slug-taken', field: 'slug', taken_by: 'djmuxes' }),
    })
    expect(open.wrapper.find('[data-test="change-locked"]').exists()).toBe(false)
    const slug = open.wrapper.get('[data-test="change-slug"]')
    await slug.setValue('MX')
    expect((slug.element as HTMLInputElement).value).toBe('mx')
    const repo = open.wrapper.get('[data-test="change-repo"]')
    expect(repo.element.parentElement!.classList.contains('whole')).toBe(true)
    await repo.setValue('it@github.com:example-org/mx.git')
    await open.wrapper.get('[data-test="change-save"]').trigger('click')
    await flushPromises()
    const window = open.wrapper.get('[data-test="project-change-window"]')
    expect(window.get('[data-test="change-repo-error"]').text()).toBe(
      'Not an address of GitHub. Like this: git@github.com:owner/name.git',
    )
    expect(open.asked.filter((a) => a.method === 'PATCH')).toEqual([])
    // the short name taken: at its field, in the window, with its holder
    await repo.setValue('git@github.com:example-org/mx.git')
    await open.wrapper.get('[data-test="change-save"]').trigger('click')
    await flushPromises()
    expect(window.get('[data-test="change-slug-error"]').text()).toBe('mx is taken by djmuxes')
    expect(open.wrapper.find('[data-test="change-repo-error"]').exists()).toBe(false)
    expect(open.asked.filter((a) => a.method === 'PATCH')).toEqual([
      {
        method: 'PATCH',
        path: BASE,
        body: { slug: 'mx', repo: 'git@github.com:example-org/mx.git' },
      },
    ])
  })

  it('test_probe_DM_235_the_project_deleted_with_its_short_name', async () => {
    // archived, no server: "Delete" -- not "Change", not "Archive"
    const { wrapper, asked, router } = await page(
      ProjectView,
      { projectId: 'pa' },
      OWNER,
      answers(project({ archived_at: '2026-12-20T10:00:00Z' }), {
        [`DELETE ${BASE}`]: () => new Response(null, { status: 204 }),
      }),
      '/projects/pa',
    )
    expect(wrapper.find('[data-test="project-change"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="archive"]').exists()).toBe(false)
    await wrapper.get('[data-test="project-delete"]').trigger('click')
    const go = wrapper.get('[data-test="delete-go"]')
    expect(go.attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="delete-slug"]').setValue('Orbit')
    expect(go.attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="delete-slug"]').setValue('orbit')
    expect(go.attributes('disabled')).toBeUndefined()
    await go.trigger('click')
    await flushPromises()
    expect(asked.filter((a) => a.method === 'DELETE')).toEqual([
      { method: 'DELETE', path: BASE, body: { confirm: 'orbit' } },
    ])
    expect(router.currentRoute.value.name).toBe('projects')
    // a box connecting right now: said in words, in the window, it stays
    const busy = await page(
      ProjectView,
      { projectId: 'pa' },
      OWNER,
      answers(project(), { [`DELETE ${BASE}`]: refusal(409, { code: 'server-connecting' }) }),
      '/projects/pa',
    )
    await busy.wrapper.get('[data-test="project-delete"]').trigger('click')
    await busy.wrapper.get('[data-test="delete-slug"]').setValue('orbit')
    await busy.wrapper.get('[data-test="delete-go"]').trigger('click')
    await flushPromises()
    const window = busy.wrapper.get('[data-test="project-delete-window"]')
    expect(window.get('[data-test="api-error"]').text()).toContain(en.project.server_connecting)
    expect(busy.router.currentRoute.value.name).not.toBe('projects')
  })

  it('test_probe_DM_235_the_admin_sees_neither', async () => {
    const { wrapper } = await page(
      ProjectView,
      { projectId: 'pa' },
      ADMIN,
      answers(project()),
      '/projects/pa',
    )
    expect(wrapper.find('[data-test="project-name"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="project-change"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="project-delete"]').exists()).toBe(false)
  })
})
