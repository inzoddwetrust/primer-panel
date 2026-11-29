import { describe, expect, it } from 'vitest'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { mount } from '@vue/test-utils'
import { ApiError } from './api/client'
import ApiErrorNote from './components/ApiErrorNote.vue'
import { createPanelI18n } from './i18n'
import { BUILT_IN } from './texts'
import { ago, dayAndTime, form, length, lengthLong } from './when'
import {
  GROUPS,
  PERMISSIONS,
  PLACE,
  REASONS,
  RESULTS,
  ROLES,
  RUN_VERBS,
  STEPS,
  VERBS,
  groupOf,
  stepKey,
  verbWord,
} from './words'

// The verbs of the machine v0.1.13 (pridem.verbs.VERBS), written out.
const MACHINE_VERBS = [
  'version',
  'status',
  'state',
  'gc',
  'register',
  'self-update',
  'ssl',
  'check',
  'install',
  'update',
  'deploy',
  'rollback',
  'doctor',
  'reinstall',
  'destroy',
  'report',
  'db',
  'backup',
  'seed',
  'verb',
  'logs',
  'start',
  'stop',
  'restart',
]

// The canvas' board "Сервер", written out: each group and its buttons.
const CANVAS = {
  product: ['deploy', 'rollback', 'restart'],
  server: ['doctor', 'self-update', 'ssl', 'gc'],
  data: ['backup', 'db'],
  danger: ['reinstall', 'destroy'],
}

function value(language: 'ru' | 'en', path: string): unknown {
  let found: unknown = BUILT_IN[language]
  for (const part of path.split('.')) {
    found = (found as Record<string, unknown> | undefined)?.[part]
  }
  return found
}

describe('the dictionary (DM-221)', () => {
  it('has a word for every verb of the machine, as a button and as history', () => {
    expect([...VERBS].sort()).toEqual([...MACHINE_VERBS].sort())
    for (const language of ['ru', 'en'] as const) {
      for (const verb of VERBS) {
        expect(value(language, `w.verb.${verb}.do`), `${language} ${verb}`).toBeTruthy()
        expect(value(language, `w.verb.${verb}.done`), `${language} ${verb}`).toBeTruthy()
        expect(value(language, `w.verb.${verb}.do`)).not.toBe(verb)
      }
    }
  })

  it('says every verb a run is named by in words, never a key (DM-221 fix 2)', () => {
    const t = (key: string, values?: Record<string, unknown>) =>
      createPanelI18n('ru').global.t(key, values ?? {})
    const te = (key: string) => createPanelI18n('ru').global.te(key)
    expect(RUN_VERBS).toEqual([
      'ssl renew',
      'ssl status',
      'db dump',
      'db restore',
      'db reset',
      'db migrate',
      'db connect',
      'agent install',
    ])
    for (const verb of [...VERBS, ...RUN_VERBS]) {
      for (const part of ['do', 'done'] as const) {
        const word = verbWord(verb, part, t, te)
        expect(word, verb).not.toContain('w.verb')
        expect(word, verb).not.toContain('«')
      }
    }
    expect(verbWord('ssl renew', 'done', t, te)).toBe('Обновление сертификата')
    expect(verbWord('agent install', 'done', t, te)).toBe('Установка связи с Панелью')
    expect(verbWord('migrate-legacy', 'done', t, te)).toBe('Команда проекта «migrate-legacy»')
    expect(t(stepKey('seed_list'))).toBe('Составили список тестовых данных')
  })

  it('puts the canvas buttons in the canvas groups; danger by the confirm by name', () => {
    expect(GROUPS).toEqual(['product', 'server', 'data', 'danger'])
    for (const [group, verbs] of Object.entries(CANVAS)) {
      for (const verb of verbs) {
        expect(groupOf(verb, verb === 'reinstall' || verb === 'destroy')).toEqual({
          group,
          more: false,
        })
      }
    }
    expect(groupOf('verb', true)).toEqual({ group: 'danger', more: false })
    for (const verb of Object.keys(PLACE)) expect(VERBS).toContain(verb)
  })

  it('has a phrase for each of the 73 steps of the machine, and one for another', () => {
    // changed by DM-221 fix 2: seed_list, seed_dry_run and ladder -- steps a
    // plan names, not a class of step
    expect(STEPS).toHaveLength(73)
    for (const language of ['ru', 'en'] as const) {
      for (const step of STEPS) expect(value(language, `w.step.${step}`), step).toBeTruthy()
    }
    expect(stepKey('release')).toBe('w.step.release')
    expect(stepKey('no_such_step')).toBe('w.step_unknown')
  })

  it('has the words of every right of a project, its title, hint and short name', () => {
    expect(PERMISSIONS).toEqual([
      'deploy_test',
      'deploy_prod',
      'seeds',
      'db',
      'passport',
      'servers',
      'project_verbs',
      'people',
      'destructive',
    ])
    for (const language of ['ru', 'en'] as const) {
      for (const permission of PERMISSIONS) {
        for (const part of ['title', 'hint', 'short']) {
          expect(value(language, `w.perm.${permission}.${part}`), permission).toBeTruthy()
        }
      }
    }
    expect(value('ru', 'w.perm.deploy_prod.short')).toBe('Выкат: бой')
  })

  it('has the words of roles, results and reasons', () => {
    for (const language of ['ru', 'en'] as const) {
      for (const [table, keys] of [
        ['role', ROLES],
        ['result', RESULTS],
        ['reason', REASONS],
      ] as const) {
        for (const key of keys) expect(value(language, `w.${table}.${key}`), key).toBeTruthy()
      }
    }
    expect(value('ru', 'w.role.test')).toBe('тестовый')
    expect(value('ru', 'w.result.incomplete')).toBe('с замечанием')
  })
})

describe('moments and lengths as the canvas says them', () => {
  const t = (key: string, values?: Record<string, unknown>) =>
    createPanelI18n('ru').global.t(key, values ?? {})
  const now = new Date(2026, 10, 29, 4, 0, 0)

  it('today, yesterday, a date; ago; a length', () => {
    expect(dayAndTime(new Date(2026, 10, 29, 2, 19).toISOString(), t, 'ru', now)).toBe(
      'сегодня 02:19',
    )
    expect(dayAndTime(new Date(2026, 10, 29, 2, 18).toISOString(), t, 'ru', now, true)).toBe(
      'сегодня в 02:18',
    )
    expect(dayAndTime(new Date(2026, 10, 28, 4, 15).toISOString(), t, 'ru', now)).toBe(
      'вчера 04:15',
    )
    expect(dayAndTime(new Date(2026, 10, 26, 10, 0).toISOString(), t, 'ru', now)).toBe('26 ноября')
    expect(ago(new Date(2026, 10, 29, 3, 59, 30).toISOString(), t, now)).toBe('30 секунд назад')
    expect(ago(new Date(2026, 10, 29, 3, 59, 30).toISOString(), t, now, true)).toBe('30 с назад')
    expect(length(58, t)).toBe('58 с')
    expect(length(120, t)).toBe('2 мин')
    expect([1, 2, 5, 11, 21, 58].map((n) => lengthLong(n, t))).toEqual([
      '1 секунду',
      '2 секунды',
      '5 секунд',
      '11 секунд',
      '21 секунду',
      '58 секунд',
    ])
    expect([1, 3, 12, 22].map(form)).toEqual(['one', 'few', 'many', 'few'])
  })
})

describe('an error of the API on the screen', () => {
  it('is a phrase by its class; its own words only under the details', () => {
    const raw = 'the Panel database is down at pool 7'
    const wrapper = mount(ApiErrorNote, {
      props: { error: new ApiError(503, 'unavailable', raw, 'req-7f3a') },
      global: { plugins: [createPanelI18n('ru')] },
    })
    expect(wrapper.get('[data-test="error-phrase"]').text()).toBe(
      value('ru', 'w.error.unavailable'),
    )
    expect(wrapper.get('[data-test="error-phrase"]').text()).not.toContain(raw)
    expect(wrapper.get('details [data-test="error-message"]').text()).toBe(raw)
    const other = mount(ApiErrorNote, {
      props: { error: new ApiError(500, 'internal_no_such', raw, null) },
      global: { plugins: [createPanelI18n('ru')] },
    })
    expect(other.get('[data-test="error-phrase"]').text()).toBe(value('ru', 'w.error.other'))
  })
})

describe('the theme', () => {
  it('has a color literal only in theme.css: no style of a component, nor panel.css', () => {
    const root = join(__dirname)
    const files = [
      join(root, 'panel.css'),
      ...readdirSync(join(root, 'views')).map((f) => join(root, 'views', f)),
      ...readdirSync(join(root, 'components')).map((f) => join(root, 'components', f)),
    ].filter((f) => f.endsWith('.vue') || f.endsWith('.css'))
    for (const file of files) {
      const text = readFileSync(file, 'utf-8')
      const style = file.endsWith('.css') ? text : text.slice(Math.max(0, text.indexOf('<style')))
      expect(style, file).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/)
    }
    const theme = readFileSync(join(root, 'theme.css'), 'utf-8')
    for (const token of ['--bg: #22272e', '--sf: #2d333b', '--ac: #539bf5', '--ok: #57ab5a']) {
      expect(theme).toContain(token)
    }
  })
})
