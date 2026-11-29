import { describe, expect, it } from 'vitest'
import PeopleView from './PeopleView.vue'
import { page } from '../testing'
import { BUILT_IN } from '../texts'

// People and rights (DM-221, the canvas' board "Люди и права").
const PROJECT = {
  id: 'pa',
  slug: 'alpha',
  name: 'alpha',
  kind: 'product',
  repo: 'git@github.com:o/alpha.git',
  archived_at: null,
}
const OWNER = {
  user: { id: 'me', telegram_id: 1, first_name: 'Me', username: null },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
}
const ANNA = {
  user: { id: 'a', telegram_id: 7000000011, first_name: 'Anna', username: null },
  is_admin: false,
  permissions: ['deploy_test'],
  effective: ['deploy_test'],
}
const INVITE = {
  id: 'i1',
  is_admin: false,
  permissions: ['seeds'],
  expires_at: '2099-12-01T00:00:00Z',
  used_at: null,
  revoked_at: null,
}

describe('people and rights', () => {
  it('a row a person, a column a right in words; the owner has all; an open invitation', async () => {
    const { wrapper } = await page(PeopleView, {}, OWNER, {
      'GET /api/v1/projects': [PROJECT],
      'GET /api/v1/projects/pa/members': [ANNA],
      'GET /api/v1/projects/pa/invites': [INVITE],
    })
    const table = wrapper.get('[data-test="people"]')
    expect(table.text()).toContain(BUILT_IN.en?.w.perm.deploy_test.short)
    expect(table.text()).not.toContain('deploy_test')
    expect(wrapper.get('[data-test="owner"]').text()).toContain(BUILT_IN.en?.people.everything)
    const anna = wrapper.get('[data-test="person-7000000011"]')
    expect(anna.findAll('.yes')).toHaveLength(1)
    expect(anna.findAll('.no')).toHaveLength(8)
    expect(wrapper.get('[data-test="pending-i1"]').findAll('.yes')).toHaveLength(1)
  })

  it('says there are no projects', async () => {
    const { wrapper } = await page(PeopleView, {}, OWNER, { 'GET /api/v1/projects': [] })
    expect(wrapper.find('[data-test="no-projects"]').exists()).toBe(true)
  })
})
