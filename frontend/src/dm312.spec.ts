import { beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory } from 'vue-router'
import { createPanelI18n } from './i18n'
import { createPanelRouter } from './router'
import { fakeApi } from './testing'
import { API_CLIENT } from './api/client'
import { BUILT_IN } from './texts'
import RunAnswer from './components/RunAnswer.vue'
import LogSearch from './components/LogSearch.vue'
import InsideBox from './components/InsideBox.vue'
import { logsAct, testAct, type Entry, type Service } from './actions'
import { LOG_LINES, LOG_SINCE } from './remembered'
import { EVERY, button, known } from './servers.fixtures'
import type { StepFact } from './run'

// DM-312 (the machine's DM-309): the logs of a server and of a container,
// "Run tests", the whole output of a product's command -- on the page.

const en = BUILT_IN.en

function fact(name: string, verify: Record<string, unknown>, status = 'ok'): StepFact {
  return { phase: 'main', stack: 'pridem-logs', name, status, reason: null, verify }
}

function answer(steps: StepFact[]) {
  return mount(RunAnswer, { props: { steps }, global: { plugins: [createPanelI18n()] } })
}

// changed by FIX DM-344: what is installed is "Inside the box" (InsideBox)
function inside(all: ReturnType<typeof known>) {
  return mount(InsideBox, {
    props: { known: all },
    global: { plugins: [createPanelI18n(), createPanelRouter(createMemoryHistory())] },
  })
}

const ENTRY = { entry: 'shop', persistent: false, services: [] } as unknown as Entry
const AUTH = { service: 'auth', state: 'running', health: null } as unknown as Service

beforeEach(() => localStorage.clear())

describe('the logs on the page', () => {
  it('test_probe_DM_312_a_search_shows_time_container_and_line', () => {
    // every line found, each with its time, whose container, its line --
    // as the box wrote it, text not markup; "more" when the box cut the list
    const lines = [
      { time: '2026-12-15T11:00:01Z', stack: 'pay', service: 'app', line: 'x b08799b2' },
      { time: '2026-12-15T11:00:02Z', stack: 'pay', service: 'worker', line: '<b>y</b>' },
      { time: '2026-12-15T11:00:03Z', stack: 'shop', service: 'app', line: 'z b08799b2' },
    ]
    const wrapper = answer([
      // changed by DM-325 (the pin v0.1.28, the machine's DM-322): the fact
      // says its pattern, and the containers named it did not find
      fact('logs_find', {
        pattern: 'b08799b2',
        found: 3,
        lines,
        truncated: true,
        missing: ['shop:gone'],
      }),
    ])
    const rows = wrapper.findAll('[data-test="logs-row"]')
    expect(rows).toHaveLength(3)
    expect(rows[1]?.text()).toContain('2026-12-15T11:00:02Z')
    expect(wrapper.findAll('[data-test="logs-where"]').map((w) => w.text())).toEqual([
      'pay · app',
      'pay · worker',
      'shop · app',
    ])
    expect(wrapper.findAll('[data-test="logs-line"]')[1]?.text()).toBe('<b>y</b>')
    expect(wrapper.get('[data-test="logs-found"] h2').text()).toBe('“b08799b2” in the logs')
    expect(wrapper.get('[data-test="logs-missing"]').text()).toContain('shop:gone')
    expect(wrapper.find('[data-test="logs-line"] b').exists()).toBe(false)
    expect(wrapper.get('[data-test="logs-more"]').text()).toBe(
      en?.logs.found.more.replace('{n}', '3'),
    )
    // nothing found: said so, no table
    const none = answer([
      fact('logs_find', { pattern: 'q', found: 0, lines: [], truncated: false, missing: [] }),
    ])
    expect(none.find('[data-test="logs-none"]').exists()).toBe(true)
    expect(none.find('[data-test="logs-more"]').exists()).toBe(false)
    expect(none.find('[data-test="logs-missing"]').exists()).toBe(false)
  })

  it('test_probe_DM_312_every_container_has_its_logs', () => {
    // ≡ at every container where the API gives the button; its count of lines
    // is the person's, the last they typed (this browser's), none at first
    const all = known({ buttons: [...EVERY, button('logs-tail')] })
    // changed by FIX DM-344: the button is a word in the container's row;
    // by the owner's word 22.12 -- a mark, the word its name and its title
    const wrapper = inside(all)
    const logs = wrapper.get('[data-test="button-logs-shop-app"]')
    expect(logs.attributes('aria-label')).toBe('Last lines')
    expect(logs.attributes('title')).toBe('Last lines')
    expect(logs.get('svg').attributes('data-icon')).toBe('logs-tail')
    expect(logs.findAll('svg path')).toHaveLength(3)
    expect(inside(known()).find('[data-test="button-logs-shop-app"]').exists()).toBe(false)
    const act = logsAct(all, ENTRY, AUTH)
    expect(act?.dialog.field?.initial).toBe('')
    expect(act?.dialog.field?.required).toBe(true)
    expect(act?.dialog.args(null, '300')).toEqual({ entry: 'shop', service: 'auth', lines: '300' })
    expect(logsAct(all, ENTRY, AUTH)?.dialog.field?.initial).toBe('300')
    expect(new RegExp(act?.dialog.field?.pattern ?? '').test('0')).toBe(false)
    const tail = answer([
      fact('logs_tail', {
        entry: 'shop',
        service: 'auth',
        count: 2,
        lines: [
          { time: 't1', line: 'one' },
          { time: 't2', line: 'two' },
        ],
      }),
    ])
    expect(tail.findAll('[data-test="tail-line"]').map((l) => l.text())).toEqual(['one', 'two'])
  })

  it('a search asks its text, since when and how many, and remembers the last two', async () => {
    // changed by FIX DM-344: the form stands in the card, no window; the card
    // queues its command itself, follows its run and shows the answer --
    // time and the line, then how many were found
    const P = '/api/v1/servers/s1'
    const api = fakeApi({
      [`POST ${P}/commands`]: { id: 'c1', state: 'queued', run_id: null },
      [`GET ${P}/commands/c1`]: { state: 'done', run_id: 'r1' },
      [`GET ${P}/runs/r1`]: {
        status: 'done',
        verdict: 'green',
        findings: {
          steps: [
            fact('logs_find', {
              lines: [{ time: 'then', stack: 'shop', service: 'app', line: 'x b08799b2' }],
              truncated: false,
              missing: ['shop:gone'],
            }),
          ],
        },
      },
    })
    const search = () =>
      mount(LogSearch, {
        props: { serverId: 's1', stacks: [{ stack: 'shop', containers: ['shop:app'] }] },
        global: {
          plugins: [createPanelI18n()],
          provide: { [API_CLIENT as symbol]: api.client },
        },
      })
    const wrapper = search()
    expect(wrapper.find('[data-test="log-open"]').exists()).toBe(false)
    const go = () => wrapper.get('[data-test="log-go"]')
    expect(go().attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="log-text"]').setValue('b08799b2')
    await wrapper.get('[data-test="log-since"]').setValue('24h')
    expect(go().attributes('disabled')).toBeDefined() // no count yet
    await wrapper.get('[data-test="log-lines"]').setValue('200')
    expect(go().attributes('disabled')).toBeUndefined()
    await go().trigger('click')
    await flushPromises()
    expect(api.asked.filter((a) => a.method === 'POST').map((a) => a.body)).toEqual([
      // changed by DM-325 (the pin v0.1.28, the machine's DM-322): a pattern
      {
        verb: 'logs-find',
        args: { pattern: 'b08799b2', since: '24h', lines: '200' },
        confirmed: true,
      },
    ])
    // changed by the owner's word 22.12: what was found opens in a wide
    // window -- when, where and the line apart; the card keeps the count
    expect(wrapper.get('[data-test="log-window"]').classes()).toContain('wide')
    expect(wrapper.findAll('[data-test="log-row"] span').map((part) => part.text())).toEqual([
      'then',
      'shop:app',
      'x b08799b2',
    ])
    await wrapper.get('[data-test="log-close"]').trigger('click')
    expect(wrapper.find('[data-test="log-row"]').exists()).toBe(false)
    await wrapper.get('[data-test="log-open"]').trigger('click')
    expect(wrapper.findAll('[data-test="log-row"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="log-count"]').text()).toContain('1')
    expect(wrapper.get('[data-test="log-missing"]').text()).toContain('shop:gone')
    expect(wrapper.find('[data-test="log-more"]').exists()).toBe(false)
    expect([localStorage.getItem(LOG_SINCE), localStorage.getItem(LOG_LINES)]).toEqual([
      '24h',
      '200',
    ])
    const again = search()
    expect((again.get('[data-test="log-since"]').element as HTMLInputElement).value).toBe('24h')
    expect((again.get('[data-test="log-text"]').element as HTMLInputElement).value).toBe('')
  })
})

describe('the tests and a command of the product', () => {
  it('test_probe_DM_312_tests_on_a_test_server_only', () => {
    // where the API gives the button -- a test server -- ✓ at the product
    const withTests = known({ buttons: [...EVERY, button('test')] })
    expect(testAct(withTests)?.verb).toBe('test')
    expect(testAct(known())).toBeNull()
    const wrapper = inside(withTests)
    expect(wrapper.text()).not.toContain('test-role')
    expect(testAct(withTests)?.dialog.args(null)).toEqual({})
  })

  it('test_probe_DM_312_a_verb_s_output_whole', () => {
    const output = Array.from({ length: 3000 }, (_, n) => `line ${n} <i>x</i>`)
    const wrapper = answer([
      fact('project_verb', { verb: 'report', service: 'app', exit_code: 0, output }),
    ])
    const text = wrapper.get('[data-test="verb-output-text"]').element.textContent ?? ''
    expect(text.split('\n')).toEqual(output)
    expect(wrapper.find('[data-test="verb-output-text"] i').exists()).toBe(false)
  })

  it('says the keys looked at, each with its access', () => {
    const wrapper = answer([
      fact(
        'key_check',
        {
          repos: [
            { repo: 'git@github.com:o/a.git', access: true, answer: [] },
            { repo: 'git@github.com:o/b.git', access: false, answer: [] },
          ],
          ok: 1,
          total: 2,
        },
        'failed',
      ),
    ])
    expect(wrapper.findAll('[data-test="key-row"]').map((r) => r.text())).toEqual([
      `git@github.com:o/a.git${en?.key.checked.ok}`,
      `git@github.com:o/b.git${en?.key.checked.no}`,
    ])
  })
})
