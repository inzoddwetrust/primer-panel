import { describe, expect, it, vi } from 'vitest'
import { CONFIG_PATH, ConfigError, loadConfig, parseConfig } from './config'

function answer(status: number, body: string): typeof fetch {
  return vi.fn(async () => new Response(body, { status })) as unknown as typeof fetch
}

// changed by DM-323: the API's origin alone, no languages of an instance
const LANGS = {}

describe('parseConfig', () => {
  it('takes an https origin', () => {
    expect(parseConfig({ apiBaseUrl: 'https://api.example.com' })).toEqual({
      apiOrigin: 'https://api.example.com',
    })
  })

  it.each([
    ['not an object', null],
    ['an array', []],
    ['no apiBaseUrl', { ...LANGS }],
    ['an empty apiBaseUrl', { apiBaseUrl: '', ...LANGS }],
    ['a scheme with no host', { apiBaseUrl: 'https://', ...LANGS }],
    ['a host with no scheme', { apiBaseUrl: 'api.example.com', ...LANGS }],
    ['http', { apiBaseUrl: 'http://api.example.com', ...LANGS }],
    ['a path', { apiBaseUrl: 'https://api.example.com/v1', ...LANGS }],
    ['a trailing slash', { apiBaseUrl: 'https://api.example.com/', ...LANGS }],
    ['a query', { apiBaseUrl: 'https://api.example.com?x=1', ...LANGS }],
    ['credentials', { apiBaseUrl: 'https://u:p@api.example.com', ...LANGS }],
    ['an unrendered placeholder', { apiBaseUrl: 'https://${API_BASE_URL}', ...LANGS }],
  ])('refuses %s', (_name, raw) => {
    expect(() => parseConfig(raw)).toThrow(ConfigError)
  })
})

describe('loadConfig', () => {
  it('reads the file at start, uncached', async () => {
    const body = '{"apiBaseUrl":"https://api.example.com"}'
    const fetchFn = answer(200, body)
    await expect(loadConfig(fetchFn)).resolves.toEqual({ apiOrigin: 'https://api.example.com' })
    expect(fetchFn).toHaveBeenCalledWith(CONFIG_PATH, { cache: 'no-store' })
  })

  it('refuses a missing file', async () => {
    await expect(loadConfig(answer(404, 'not found'))).rejects.toThrow('answered 404')
  })

  it('refuses a body that is not JSON', async () => {
    await expect(loadConfig(answer(200, '<html>'))).rejects.toThrow('is not JSON')
  })
})
