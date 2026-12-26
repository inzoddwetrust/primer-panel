import { describe, expect, it } from 'vitest'
import UpdateWindow from './components/UpdateWindow.vue'
import ProjectView from './views/ProjectView.vue'
import type { Product } from './components'
import type { Me } from './stores/me'
import { page } from './testing'
import { BUILT_IN } from './texts'
import { productChoices, type Dates } from './updates'

// DM-235, delivery 2: the window "Update" says no going back unsaid (the
// owner found it on 21.12) -- a server on a branch opens on its branch's
// newest, on a commit on what runs; a release is "the newest release"; one
// whose code is older than what runs (by the dates of the commits, never of
// the tag) is said in yellow and its button is "Go back to"; with no dates
// no release is called newer than a commit. The repositories of a project:
// the owner of the Panel changes the list, asked before a removal; the
// project's admin reads it whole, with no button.
const en = BUILT_IN.en
const RUNS = '97634c4e1f2a3b4c5d6e7f8091a2b3c4d5e6f708'
const ME = {
  user: { id: 'me', telegram_id: 99, first_name: 'Me', username: null },
  is_superadmin: true,
  projects: [],
  panel_grants: [],
} as unknown as Me

function product(kind: Product['kind'], release = RUNS): Product {
  return {
    stack: 'orbit',
    release,
    ref: kind === 'tag' ? release : kind === 'branch' ? 'develop' : RUNS,
    kind,
    remote: { unmeasured: 'no mirror' },
  } as unknown as Product
}

// v1.0.8: its tag set on the 26th on code of the 18th; what runs -- of the 20th
const OLD_CODE: Dates = {
  tags: { 'v1.0.8': { tagged_at: '2026-12-26T14:02:00Z', committed_at: '2026-12-18T11:40:00Z' } },
  running: '2026-12-20T09:15:00Z',
  head: {
    commit: 'a91c3e2aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
    committed_at: '2026-12-26T14:31:00Z',
  },
}
const NEW_CODE: Dates = {
  ...OLD_CODE,
  tags: { 'v1.0.8': { tagged_at: '2026-12-26T14:02:00Z', committed_at: '2026-12-22T10:00:00Z' } },
}

async function window(choices: ReturnType<typeof productChoices>, install = null as unknown) {
  return page(
    UpdateWindow,
    {
      serverId: 's1',
      subject: 'orbit',
      kind: 'product',
      product: 'orbit',
      role: 'test',
      choices,
      going: null,
      error: null,
      starting: false,
      install,
    },
    ME,
    {},
  )
}

const chosen = (wrapper: Awaited<ReturnType<typeof window>>['wrapper']) =>
  wrapper
    .findAll('[role=radiogroup] label')
    .filter((label) => (label.find('input').element as HTMLInputElement).checked)
    .map((label) => label.attributes('data-test'))

describe('DM-235, delivery 2', () => {
  it('test_probe_DM_235_on_a_branch_its_newest_is_chosen', async () => {
    // a branch: its newest; a commit: what runs, the button not to be pressed;
    // a tag: the newer release
    const branch = await window(productChoices(product('branch'), ['v1.0.8'], 'develop', OLD_CODE))
    expect(chosen(branch.wrapper)).toEqual(['version-branch'])
    const commit = await window(productChoices(product('commit'), ['v1.0.8'], null, OLD_CODE))
    expect(chosen(commit.wrapper)).toEqual(['version-current'])
    expect(commit.wrapper.get('[data-test="update-go"]').attributes('disabled')).toBeDefined()
    const tag = await window(productChoices(product('tag', 'v1.0.7'), ['v1.0.8', 'v1.0.7'], null))
    expect(chosen(tag.wrapper)).toEqual(['version-newest'])
  })

  it('test_probe_DM_235_the_release_is_called_the_newest_release', async () => {
    const { wrapper } = await window(
      productChoices(product('branch'), ['v1.0.8'], 'develop', NEW_CODE),
    )
    const note = wrapper.get('[data-test="version-newest"] small').text()
    expect(note.startsWith(en.update.newest_release)).toBe(true)
    // the moment beside it is the tag's; the branch -- its newest commit
    expect(note).not.toBe(en.update.newest_release)
    expect(wrapper.get('[data-test="version-branch"] small').text()).toMatch(/^a91c3e2 · /)
  })

  it('test_probe_DM_235_an_older_one_says_go_back', async () => {
    // a new tag on old code: older than what runs -- by the commits' dates
    const older = await window(productChoices(product('branch'), ['v1.0.8'], 'develop', OLD_CODE))
    await older.wrapper.get('[data-test="version-newest"] input').setValue(true)
    expect(older.wrapper.get('[data-test="update-older"]').text()).toBe(en.update.older)
    expect(older.wrapper.get('[data-test="update-go"]').text()).toBe('Go back to v1.0.8')
    // the pair: its code newer than what runs -- "Update to", no yellow
    const newer = await window(productChoices(product('branch'), ['v1.0.8'], 'develop', NEW_CODE))
    await newer.wrapper.get('[data-test="version-newest"] input').setValue(true)
    expect(newer.wrapper.find('[data-test="update-older"]').exists()).toBe(false)
    expect(newer.wrapper.get('[data-test="update-go"]').text()).toBe('Update to v1.0.8')
  })

  it('test_probe_DM_235_no_dates_no_newer', async () => {
    const { wrapper } = await window(productChoices(product('commit'), ['v1.0.8'], null, null))
    expect(chosen(wrapper)).toEqual(['version-current'])
    const note = wrapper.get('[data-test="version-newest"] small').text()
    expect(note).toBe(en.update.release)
    await wrapper.get('[data-test="version-newest"] input').setValue(true)
    expect(wrapper.find('[data-test="update-older"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="update-go"]').text()).toBe('Update to v1.0.8')
  })

  it('test_probe_DM_235_no_app_names_the_repository_and_who_installs', async () => {
    const install = {
      repo: 'example-org/orbit',
      account: 'example-org',
      url: 'https://github.com/apps/made-up/installations/new',
    }
    const { wrapper } = await window(
      productChoices(product('commit'), ['v1.0.7'], null, null),
      install,
    )
    const box = wrapper.get('[data-test="update-install"]')
    expect(box.text()).toContain('The Panel’s GitHub app is not on example-org/orbit')
    expect(box.text()).toContain('The owner of example-org installs it.')
    const link = box.get('a')
    expect(link.attributes('href')).toBe(install.url)
    expect(link.text()).toBe(en.update.no_app_link)
    // the versions below are still offered: the server's
    expect(wrapper.find('[data-test="version-newest"]').exists()).toBe(true)
  })
})

describe('DM-235, delivery 2: the repositories of a project', () => {
  const PROJECT = {
    id: 'pa',
    slug: 'alpha',
    name: 'Alpha',
    kind: 'product',
    repo: 'git@github.com:example-org/orbit.git',
    archived_at: null,
  }
  const LIST = [
    { repo: 'example-org/orbit', product: true },
    { repo: 'example-org/orbit-brand', product: false },
  ]
  const answers = (removed: unknown[]) => ({
    'GET /api/v1/projects/pa': PROJECT,
    'GET /api/v1/projects/pa/members': [],
    'GET /api/v1/projects/pa/invites': [],
    'GET /api/v1/permissions': [],
    'GET /api/v1/users': [],
    'GET /api/v1/servers?project_id=pa': [],
    'GET /api/v1/projects/pa/repos': LIST,
    'POST /api/v1/projects/pa/repos': (body: unknown) => {
      removed.push(['POST', body])
      return new Response(JSON.stringify(LIST))
    },
    'DELETE /api/v1/projects/pa/repos/example-org/orbit-brand': () => {
      removed.push(['DELETE'])
      return new Response(null, { status: 204 })
    },
  })

  it('test_probe_DM_235_only_the_owner_changes_the_list', async () => {
    const sent: unknown[] = []
    const owner = await page(ProjectView, { projectId: 'pa' }, ME, answers(sent), '/projects/pa')
    const rows = owner.wrapper.findAll('[data-test^="repo-example"]')
    expect(rows.map((r) => r.attributes('data-test'))).toEqual([
      'repo-example-org/orbit',
      'repo-example-org/orbit-brand',
    ])
    // the product's: always, no button
    expect(rows[0]!.find('[data-test="repo-remove"]').exists()).toBe(false)
    // "Remove" asks first, says what it costs; "Cancel" -- nothing sent
    await rows[1]!.get('[data-test="repo-remove"]').trigger('click')
    const asked = owner.wrapper.get('[data-test="repo-remove-window"]')
    expect(asked.text()).toContain(en.repos.remove_why)
    await asked.get('[data-test="repo-remove-cancel"]').trigger('click')
    expect(sent).toEqual([])
    await rows[1]!.get('[data-test="repo-remove"]').trigger('click')
    await owner.wrapper.get('[data-test="repo-remove-go"]').trigger('click')
    await new Promise((done) => setTimeout(done, 0))
    expect(sent).toEqual([['DELETE']])
    await owner.wrapper.get('[data-test="repo-new"]').setValue('example-org/relay')
    await owner.wrapper.get('[data-test="repo-add"]').trigger('submit')
    await new Promise((done) => setTimeout(done, 0))
    expect(sent).toEqual([['DELETE'], ['POST', { repo: 'example-org/relay' }]])
    // the project's admin: the list whole, no button and no field
    const admin = { ...ME, is_superadmin: false } as unknown as Me
    const read = await page(ProjectView, { projectId: 'pa' }, admin, answers([]), '/projects/pa')
    expect(read.wrapper.findAll('[data-test^="repo-example"]')).toHaveLength(2)
    expect(read.wrapper.find('[data-test="repo-remove"]').exists()).toBe(false)
    expect(read.wrapper.find('[data-test="repo-add"]').exists()).toBe(false)
  })
})
