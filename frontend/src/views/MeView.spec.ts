import { BUILT_IN } from '../texts'
import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import MeView from './MeView.vue'
import { API_CLIENT, createApiClient, type ApiClient } from '../api/client'
import { RUNTIME_CONFIG } from '../config-key'
import { createPanelI18n } from '../i18n'
import { createPanelRouter } from '../router'
import { useMeStore } from '../stores/me'

const ME = {
  user: { id: 'u1', telegram_id: 7000000011, first_name: 'Anna', username: 'anna' },
  is_superadmin: false,
  projects: [
    {
      project: { id: 'p1', slug: 'alpha', name: 'Alpha', kind: 'product' },
      is_admin: true,
      permissions: ['deploy_test', 'people'],
    },
  ],
  panel_grants: [],
}

function api(response: () => Response) {
  const fetchFn = vi.fn(async () => response()) as unknown as typeof fetch
  return { client: createApiClient({ origin: 'https://api.example.com', fetchFn }), fetchFn }
}

async function page(client: ApiClient) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createPanelRouter(createMemoryHistory())
  await router.push('/')
  const store = useMeStore()
  await store.load(client)
  const wrapper = mount(MeView, {
    global: {
      plugins: [pinia, router, createPanelI18n()],
      provide: {
        [API_CLIENT as symbol]: client,
        [RUNTIME_CONFIG as symbol]: {
          apiOrigin: 'https://api.example.com',
        },
      },
    },
  })
  return { wrapper, router, store }
}

describe('the page of the person', () => {
  it('shows /api/v1/me', async () => {
    const { wrapper } = await page(api(() => new Response(JSON.stringify(ME))).client)
    expect(wrapper.get('[data-test="name"]').text()).toBe('Anna')
    expect(wrapper.get('[data-test="telegram-id"]').text()).toContain('7000000011')
    expect(wrapper.get('[data-test="projects"]').text()).toContain('Alpha')
    // changed by DM-221: the rights in the dictionary's words, not codes
    expect(wrapper.get('[data-test="projects"]').text()).toContain(
      BUILT_IN.en?.w.perm.deploy_test.title.toLowerCase(),
    )
    expect(wrapper.get('[data-test="projects"]').text()).not.toContain('deploy_test')
    expect(wrapper.find('[data-test="superadmin"]').exists()).toBe(false)
    // Changed by DM-152: the way to the screens of access
    expect(wrapper.find('[data-test="projects-link"]').exists()).toBe(true)
  })

  it('shows an error of the API by its class, message and request', async () => {
    const body = '{"error":{"class":"forbidden","message":"The account is deactivated"}}'
    const { wrapper } = await page(
      api(() => new Response(body, { status: 403, headers: { 'X-Request-ID': 'req-7' } })).client,
    )
    expect(wrapper.get('[data-test="error-class"]').text()).toBe('forbidden')
    expect(wrapper.get('[data-test="error-message"]').text()).toBe('The account is deactivated')
    // changed by DM-221: the request's id is under the technical details
    expect(wrapper.get('[data-test="api-error"] details').text()).toContain('req-7')
  })

  it('signs out and shows the sign-in', async () => {
    let call = 0
    const { client, fetchFn } = api(() =>
      ++call === 1 ? new Response(JSON.stringify(ME)) : new Response(null, { status: 204 }),
    )
    const { wrapper, router, store } = await page(client)
    await wrapper.get('[data-test="logout"]').trigger('click')
    await flushPromises()
    expect(fetchFn).toHaveBeenLastCalledWith(
      'https://api.example.com/auth/logout',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    )
    expect(store.me).toBeNull()
    expect(router.currentRoute.value.name).toBe('login')
  })

  it('keeps a refused sign-out on the screen (DM-212)', async () => {
    let calls = 0
    const fetchFn = vi.fn(async () => {
      calls += 1
      if (calls === 1) return new Response(JSON.stringify(ME))
      return new Response('{"error":{"class":"unavailable","message":"Redis is down"}}', {
        status: 503,
      })
    }) as unknown as typeof fetch
    const client = createApiClient({ origin: 'https://api.example.com', fetchFn })
    const { wrapper, router, store } = await page(client)
    await wrapper.get('[data-test="logout"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="error-class"]').text()).toBe('unavailable')
    expect(store.me).not.toBeNull()
    expect(router.currentRoute.value.name).not.toBe('login')
  })

  it('test_probe_DM_249_front_connect_address_for_who_holds_mcp', async () => {
    // with the right: the address is the API's own origin at /mcp
    const holder = { ...ME, panel_grants: ['mcp'] }
    const held = await page(api(() => new Response(JSON.stringify(holder))).client)
    expect(held.wrapper.get('[data-test="mcp-address"]').text()).toContain(
      'https://api.example.com/mcp',
    )
    expect(held.wrapper.get('[data-test="mcp-claude"]').text()).toBe(BUILT_IN.en?.me.mcp.claude)
    expect(held.wrapper.get('[data-test="mcp-chatgpt"]').text()).toBe(BUILT_IN.en?.me.mcp.chatgpt)
    expect(held.wrapper.get('[data-test="mcp-signin"]').text()).toBe(BUILT_IN.en?.me.mcp.signin)
    // the superadmin holds it always
    const owner = { ...ME, is_superadmin: true }
    const owned = await page(api(() => new Response(JSON.stringify(owner))).client)
    expect(owned.wrapper.find('[data-test="mcp"]').exists()).toBe(true)
    // the pair: without the right, or with another right, there is no block
    const none = await page(api(() => new Response(JSON.stringify(ME))).client)
    expect(none.wrapper.find('[data-test="mcp"]').exists()).toBe(false)
    const other = { ...ME, panel_grants: ['support'] }
    const others = await page(api(() => new Response(JSON.stringify(other))).client)
    expect(others.wrapper.find('[data-test="mcp"]').exists()).toBe(false)
  })
})
