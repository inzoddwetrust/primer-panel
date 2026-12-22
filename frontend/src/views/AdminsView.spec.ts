import { describe, expect, it } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import AdminsView from './AdminsView.vue'
import { page, person } from '../testing'

const SUPER = {
  user: { id: 's', telegram_id: 1, first_name: 'Super', username: null },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
}
// The API's list, written out, with a permission no admin has yet.
const LIST = { permissions: ['deploy_test', 'seeds', 'people', 'brand_new'] }
const A = { id: 'pa', slug: 'a', name: 'A', kind: 'product', repo: 'r', archived_at: null }
const B = { id: 'pb', slug: 'b', name: 'B', kind: 'product', repo: 'r', archived_at: null }

function admin(id: string, telegramId: number, permissions: string[]) {
  return {
    user: person(id, telegramId, id),
    is_admin: true,
    permissions,
    effective: [...permissions, 'people'],
    granted_by: 's',
    granted_at: '2026-11-24T00:00:00Z',
  }
}

function answers(extra: Record<string, unknown> = {}) {
  return {
    'GET /api/v1/permissions': LIST,
    'GET /api/v1/projects': [A, B],
    'GET /api/v1/projects/pa/members': [admin('x', 11, ['deploy_test'])],
    'GET /api/v1/projects/pb/members': [admin('y', 21, ['seeds'])],
    ...extra,
  }
}

describe('the superadmin’s admins × permissions', () => {
  it('test_probe_DM_152_new_permission_is_off_in_every_row', async () => {
    // The columns are the API's list: a permission no admin holds is a column,
    // off in every row. The pair: a held one is on where it is held.
    const { wrapper } = await page(AdminsView, {}, SUPER, answers())
    const columns = wrapper.findAll('th[data-test^="col-"]').map((th) => th.attributes('data-test'))
    expect(columns).toEqual(['col-deploy_test', 'col-seeds', 'col-people', 'col-brand_new'])
    for (const row of ['row-a-11', 'row-b-21']) {
      const box = wrapper.get(`[data-test="${row}"] [data-test="cell-brand_new"]`)
      expect((box.element as HTMLInputElement).checked).toBe(false)
    }
    const held = wrapper.get('[data-test="row-a-11"] [data-test="cell-deploy_test"]')
    expect((held.element as HTMLInputElement).checked).toBe(true)
    const people = wrapper.get('[data-test="row-a-11"] [data-test="cell-people"]')
    expect((people.element as HTMLInputElement).checked).toBe(true)
    expect((people.element as HTMLInputElement).disabled).toBe(true)
  })

  it('turns a column on row by row and stops at an error', async () => {
    const { wrapper, asked } = await page(
      AdminsView,
      {},
      SUPER,
      answers({
        'PUT /api/v1/projects/pa/members/x/permissions': () =>
          new Response('{"error":{"class":"conflict","message":"The project is archived"}}', {
            status: 409,
          }),
        'PUT /api/v1/projects/pb/members/y/permissions': [],
      }),
    )
    await wrapper.get('[data-test="all-brand_new"]').trigger('click')
    await flushPromises()
    const puts = asked.filter((a) => a.method === 'PUT')
    expect(puts.map((a) => [a.path, a.body])).toEqual([
      ['/api/v1/projects/pa/members/x/permissions', { permissions: ['deploy_test', 'brand_new'] }],
    ])
    expect(wrapper.get('[data-test="error-class"]').text()).toBe('conflict')
  })

  it('turns a column on in every row where it is off, one request each', async () => {
    const { wrapper, asked } = await page(
      AdminsView,
      {},
      SUPER,
      answers({
        'PUT /api/v1/projects/pa/members/x/permissions': [],
        'PUT /api/v1/projects/pb/members/y/permissions': [],
      }),
    )
    await wrapper.get('[data-test="all-seeds"]').trigger('click')
    await flushPromises()
    const puts = asked.filter((a) => a.method === 'PUT')
    // y holds seeds already: only x is asked
    expect(puts.map((a) => [a.path, a.body])).toEqual([
      ['/api/v1/projects/pa/members/x/permissions', { permissions: ['deploy_test', 'seeds'] }],
    ])
    // the row is read back from the API after its request
    expect(asked.filter((a) => a.path === '/api/v1/projects/pa/members').length).toBe(2)
    // twin REPEAT: with every row on, nothing is asked
    const before = asked.length
    await wrapper.get('[data-test="all-people"]').trigger('click')
    await flushPromises()
    expect(asked.length).toBe(before)
  })

  it('asks before taking a permission from an admin, naming the staff it reaches', async () => {
    const staff = {
      user: person('z', 12, 'z'),
      is_admin: false,
      permissions: ['deploy_test'],
      effective: ['deploy_test'],
      granted_by: 'x',
      granted_at: '2026-11-24T00:00:00Z',
    }
    const { wrapper, asked } = await page(
      AdminsView,
      {},
      SUPER,
      answers({
        'GET /api/v1/projects/pa/members': [admin('x', 11, ['deploy_test']), staff],
        'PUT /api/v1/projects/pa/members/x/permissions': [],
      }),
    )
    await wrapper.get('[data-test="row-a-11"] [data-test="cell-deploy_test"]').trigger('change')
    await flushPromises()
    expect(wrapper.get('[data-test="confirm-message"]').text()).toContain('1')
    expect(asked.some((a) => a.method === 'PUT')).toBe(false)
    await wrapper.get('[data-test="confirm-yes"]').trigger('click')
    await flushPromises()
    expect(asked.find((a) => a.method === 'PUT')?.body).toEqual({ permissions: [] })
  })

  // DM-249: who may connect an AI assistant -- the right `mcp`
  const USERS = [
    { ...person('s', 1, 'Super'), created_at: 'c', deactivated_at: null },
    { ...person('x', 11, 'Xa'), username: 'xa', created_at: 'c', deactivated_at: null },
    { ...person('y', 21, 'Yo'), created_at: 'c', deactivated_at: null },
    { ...person('z', 31, 'Gone'), created_at: 'c', deactivated_at: '2026-12-01T00:00:00Z' },
  ]
  const grant = (id: string, user: string, kind: string, revoked: string | null = null) => ({
    id,
    user_id: user,
    grant: kind,
    granted_by: 's',
    granted_at: 'g',
    revoked_at: revoked,
  })
  const mcp = (extra: Record<string, unknown> = {}) =>
    page(
      AdminsView,
      {},
      SUPER,
      answers({
        'GET /api/v1/users': USERS,
        'GET /api/v1/panel-grants': [
          grant('g1', 'y', 'mcp'),
          grant('g0', 'x', 'mcp', '2026-12-02T00:00:00Z'),
          grant('g2', 'x', 'support'),
        ],
        ...extra,
      }),
    )
  const box = (wrapper: Awaited<ReturnType<typeof mcp>>['wrapper'], telegram: number) =>
    wrapper.get(`[data-test="mcp-${telegram}"] [data-test="mcp-switch"]`)
      .element as HTMLInputElement

  it('test_probe_DM_249_front_mcp_rows_by_the_grants_in_force', async () => {
    const { wrapper } = await mcp()
    // the deactivated are not shown
    expect(
      wrapper.findAll('[data-test^="mcp-"][data-test$="1"]').map((r) => r.attributes('data-test')),
    ).toEqual(['mcp-1', 'mcp-11', 'mcp-21'])
    expect(wrapper.find('[data-test="mcp-31"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="mcp-11"]').text()).toContain('@xa')
    // a grant in force is on; a revoked one, or another right, is not
    expect(box(wrapper, 21).checked).toBe(true)
    expect(box(wrapper, 11).checked).toBe(false)
    // the superadmin: on, not to be changed, "always"
    expect(box(wrapper, 1).checked).toBe(true)
    expect(box(wrapper, 1).disabled).toBe(true)
    expect(wrapper.get('[data-test="mcp-1"] [data-test="mcp-always"]').text()).toBe('always')
    expect(wrapper.find('[data-test="mcp-21"] [data-test="mcp-always"]').exists()).toBe(false)
    expect(box(wrapper, 21).disabled).toBe(false)
  })

  it('test_probe_DM_249_front_mcp_given_and_taken', async () => {
    const { wrapper, asked } = await mcp({
      'POST /api/v1/panel-grants': grant('g3', 'x', 'mcp'),
      'POST /api/v1/panel-grants/g1/revoke': grant('g1', 'y', 'mcp', '2026-12-22T00:00:00Z'),
      'POST /api/v1/panel-grants/g3/revoke': grant('g3', 'x', 'mcp', '2026-12-22T00:00:00Z'),
    })
    const posts = () => asked.filter((a) => a.method === 'POST').map((a) => [a.path, a.body])
    await wrapper.get('[data-test="mcp-11"] [data-test="mcp-switch"]').setValue(true)
    await flushPromises()
    expect(posts()).toEqual([['/api/v1/panel-grants', { user_id: 'x', grant: 'mcp' }]])
    expect(box(wrapper, 11).checked).toBe(true)
    // taken: the revoke of the grant in force -- the one just given, not the
    // revoked one of before, not another right's
    await wrapper.get('[data-test="mcp-11"] [data-test="mcp-switch"]').setValue(false)
    await wrapper.get('[data-test="mcp-21"] [data-test="mcp-switch"]').setValue(false)
    await flushPromises()
    expect(posts().slice(1)).toEqual([
      ['/api/v1/panel-grants/g3/revoke', undefined],
      ['/api/v1/panel-grants/g1/revoke', undefined],
    ])
    expect(box(wrapper, 11).checked).toBe(false)
    expect(box(wrapper, 21).checked).toBe(false)
  })

  it('test_probe_DM_249_front_mcp_refused_says_so_and_goes_back', async () => {
    const refused = () =>
      new Response('{"error":{"class":"conflict","message":"The person is deactivated"}}', {
        status: 409,
      })
    const { wrapper } = await mcp({
      'POST /api/v1/panel-grants': refused,
      'POST /api/v1/panel-grants/g1/revoke': refused,
    })
    await wrapper.get('[data-test="mcp-11"] [data-test="mcp-switch"]').setValue(true)
    await flushPromises()
    expect(box(wrapper, 11).checked).toBe(false)
    expect(wrapper.get('[data-test="mcp-11"]').text()).toContain('The person is deactivated')
    await wrapper.get('[data-test="mcp-21"] [data-test="mcp-switch"]').setValue(false)
    await flushPromises()
    expect(box(wrapper, 21).checked).toBe(true)
    expect(wrapper.get('[data-test="mcp-21"]').text()).toContain('The person is deactivated')
    // the pair: a row not touched says nothing
    expect(wrapper.get('[data-test="mcp-1"]').text()).not.toContain('deactivated')
  })
})
