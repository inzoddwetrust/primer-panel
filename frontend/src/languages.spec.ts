import { afterEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { useI18n } from 'vue-i18n'
import LanguageSwitch from './components/LanguageSwitch.vue'
import { CODES } from './codes'
import { PACKAGES, historyTitle } from './history'
import { createPanelI18n } from './i18n'
import { BUILT_IN, LANGUAGES, startLanguage } from './texts'
import { ago, lengthLong } from './when'

// The Panel in two languages (the owner's word 21.12): English and Russian,
// every word of the page from the texts, the person's choice kept, a number
// and its word agreeing in both, a name of the server's data never
// translated. Each probe names the mutation that turns it red.

function flat(texts: object, prefix = ''): Record<string, string> {
  return Object.fromEntries(
    Object.entries(texts).flatMap(([key, value]) =>
      typeof value === 'object' && value !== null
        ? Object.entries(flat(value as object, `${prefix}${key}.`))
        : [[`${prefix}${key}`, String(value)]],
    ),
  )
}
const named = (text: string): string[] => [...new Set(text.match(/\{[\w!]+\}/g) ?? [])].sort()
const CYRILLIC = /[А-Яа-яЁё]/
const WORD = /[A-Za-z]{3}/

afterEach(() => {
  localStorage.clear()
  document.documentElement.lang = ''
})

describe('the two languages', () => {
  // mutation: a key deleted from ru.json, or one added to en.json alone
  it('test_probe_languages_every_text_in_both', () => {
    const en = flat(BUILT_IN.en)
    const ru = flat(BUILT_IN.ru)
    expect(Object.keys(ru).sort()).toEqual(Object.keys(en).sort())
    // mutation: `{name}` of a Russian text misspelled -- the page would show it raw
    for (const key of Object.keys(en)) expect(named(ru[key] ?? ''), key).toEqual(named(en[key]!))
    expect(Object.keys(CODES['ru'] ?? {}).sort()).toEqual(Object.keys(CODES['en'] ?? {}).sort())
    for (const [code, text] of Object.entries(CODES['en'] ?? {})) {
      expect(named(CODES['ru']?.[code] ?? ''), code).toEqual(named(text))
    }
  })

  // mutation: an English sentence left in ru.json
  it('test_probe_languages_russian_is_russian', () => {
    // what is the same in every language: a brand's name, a language's own
    // name, a line of marks and names of the data alone
    const SAME = ['me.telegram_id', 'lang.en']
    const left = Object.entries(flat(BUILT_IN.ru)).filter(
      ([key, text]) =>
        !SAME.includes(key) && !CYRILLIC.test(text) && WORD.test(text.replace(/\{[\w!]+\}/g, '')),
    )
    expect(left).toEqual([])
    expect(Object.values(flat(BUILT_IN.en)).filter((text) => CYRILLIC.test(text))).toEqual([
      BUILT_IN.en.lang.ru,
    ])
  })

  // mutation: the plural rule of ./i18n dropped (every number takes one form),
  // or a text's forms cut to one
  it('test_probe_languages_a_number_and_its_word_agree', () => {
    const at = (minutes: number) => new Date(Date.UTC(2026, 11, 21, 9, 0) - minutes * 60_000)
    const now = new Date(Date.UTC(2026, 11, 21, 9, 0))
    const said = (language: string, minutes: number[]) => {
      const { t } = createPanelI18n(language).global
      return minutes.map((m) => ago(at(m).toISOString(), t, now))
    }
    expect(said('en', [1, 2, 5, 21])).toEqual([
      '1 minute ago',
      '2 minutes ago',
      '5 minutes ago',
      '21 minutes ago',
    ])
    expect(said('ru', [1, 2, 5, 11, 21, 22, 25])).toEqual([
      '1 минуту назад',
      '2 минуты назад',
      '5 минут назад',
      '11 минут назад',
      '21 минуту назад',
      '22 минуты назад',
      '25 минут назад',
    ])
    const ru = createPanelI18n('ru').global.t
    expect([1, 3, 12].map((n) => lengthLong(n, ru))).toEqual([
      '1 секунду',
      '3 секунды',
      '12 секунд',
    ])
    expect([1, 2, 5].map((n) => ru('apply.not_applied', { n }))).toEqual([
      '1 изменение не применено',
      '2 изменения не применены',
      '5 изменений не применено',
    ])
    const en = createPanelI18n('en').global.t
    expect([1, 2].map((n) => en('apply.not_applied', { n }))).toEqual([
      '1 change not applied',
      '2 changes not applied',
    ])
    expect([1, 7].map((n) => en('inside.parts', { n }))).toEqual(['1 part', '7 parts'])
  })

  // mutation: a text with `{n}` and a noun after it left in one form
  it('test_probe_languages_no_count_without_its_forms', () => {
    // a count whose word changes with it names its forms; an abbreviation
    // ("5 min"), a colon form ("parts: 5") and a number that is no count (a
    // version, a step) need none -- listed here, so a new one is a decision
    const PLAIN = new Set([
      'fleet.sum.of',
      'fleet.sum.offline',
      'fleet.sum.behind_on',
      'fleet.store_take',
      'server.ill',
      'run.warnings',
      'passport.version_n',
      'passport.copy_same',
      'passport.copy_behind',
      'key.left',
      'w.time.s',
      'w.time.min',
      'w.time.h',
      'w.time.s_ago',
      'act.size.mb',
      'act.size.kb',
      'act.size.b',
      'comp.machine.parts',
      'comp.machine.ill',
      'connect.refused',
      'secrets.left',
      'install.step',
      'install.step_of',
      'backups.panel.taken',
      'apply.lead',
      'logs.search.count',
      'logs.found.more',
      'update.card_step',
      'update.card_step_of',
      'inside.ill',
    ])
    for (const language of LANGUAGES) {
      const forms = language === 'ru' ? 3 : 2
      for (const [key, text] of Object.entries(flat(BUILT_IN[language]))) {
        if (!text.includes('{n}') || PLAIN.has(key)) continue
        expect(text.split(' | ').length, `${language} ${key}`).toBe(forms)
      }
    }
  })
})

describe("the person's language", () => {
  // mutation: `keepLanguage` not called by the switch, or `startLanguage`
  // not reading what was kept
  it('test_probe_languages_the_choice_is_kept', async () => {
    const Line = defineComponent({
      setup() {
        const { t } = useI18n()
        return () => h('p', { 'data-test': 'line' }, t('menu.fleet'))
      },
    })
    const Page = defineComponent({ render: () => h('div', [h(LanguageSwitch), h(Line)]) })
    const wrapper = mount(Page, { global: { plugins: [createPanelI18n()] } })
    expect(wrapper.get('[data-test="line"]').text()).toBe(BUILT_IN.en.menu.fleet)
    expect(wrapper.get('[data-test="language-en"]').attributes('aria-pressed')).toBe('true')
    await wrapper.get('[data-test="language-ru"]').trigger('click')
    // the page speaks it at once
    expect(wrapper.get('[data-test="line"]').text()).toBe(BUILT_IN.ru.menu.fleet)
    expect(wrapper.get('[data-test="language-ru"]').attributes('aria-pressed')).toBe('true')
    expect(document.documentElement.lang).toBe('ru')
    // and the next time too: a page opened anew starts in it
    expect(startLanguage()).toBe('ru')
    expect(createPanelI18n().global.locale.value).toBe('ru')
    await wrapper.get('[data-test="language-en"]').trigger('click')
    expect(startLanguage()).toBe('en')
  })

  // mutation: a language kept that the Panel does not speak taken as it is
  it('test_probe_languages_an_unknown_choice_is_english', () => {
    localStorage.setItem('panel.language', 'xx')
    expect(startLanguage()).toBe('en')
  })
})

describe('a name of the data', () => {
  // mutation: `hist.update_brand` back -- the Panel's own word for the packages
  it('test_probe_languages_history_names_what_was_updated_by_its_data_name', () => {
    const title = historyTitle('update', { component: 'brand' })
    expect(title).toEqual({ key: 'hist.update_component', params: { name: PACKAGES } })
    const other = historyTitle('update', { component: 'relay' })
    expect(other).toEqual({ key: 'hist.update_component', params: { name: 'relay' } })
    for (const language of LANGUAGES) {
      const { t } = createPanelI18n(language).global
      // the name stands as it is in both languages
      expect(t(title!.key, title!.params ?? {})).toContain(PACKAGES)
      expect(t(other!.key, other!.params ?? {})).toContain('relay')
      expect('update_brand' in BUILT_IN[language].hist).toBe(false)
    }
  })
})
