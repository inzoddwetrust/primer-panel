import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import LiveButton from './LiveButton.vue'

// The one rule of a button with a request (DM-229, board "Кнопки: состояния").

function deferred() {
  let resolve: (value: unknown) => void = () => {}
  const promise = new Promise((done) => (resolve = done))
  return { promise, resolve }
}

describe('a live button', () => {
  afterEach(() => vi.useRealTimers())

  it('is inactive with a spinner while its request goes: a second press does nothing', async () => {
    const going = deferred()
    const act = vi.fn(() => going.promise)
    const wrapper = mount(LiveButton, {
      props: { act, busy: 'Queueing…', done: 'Queued' },
      slots: { default: 'Check' },
    })
    await wrapper.trigger('click')
    await wrapper.trigger('click')
    expect(act).toHaveBeenCalledTimes(1)
    expect(wrapper.attributes('disabled')).toBeDefined()
    expect(wrapper.find('.spin').exists()).toBe(true)
    expect(wrapper.text()).toBe('Queueing…')
    going.resolve(true)
    await flushPromises()
    expect(wrapper.attributes('disabled')).toBeUndefined()
    expect(wrapper.attributes('data-flash')).toBe('ok')
    expect(wrapper.find('.tick').exists()).toBe(true)
    expect(wrapper.text()).toBe('Queued')
  })

  it('flashes red when its request fails, by `false` or by throwing', async () => {
    for (const act of [async () => false, async () => Promise.reject(new Error('no'))]) {
      const wrapper = mount(LiveButton, { props: { act }, slots: { default: 'Save' } })
      await wrapper.trigger('click')
      await flushPromises()
      expect(wrapper.attributes('data-flash')).toBe('err')
      expect(wrapper.classes()).toContain('flash-err')
      expect(wrapper.text()).toBe('Save')
    }
  })

  it('does not flash when nothing was sent, and the flash goes', async () => {
    vi.useFakeTimers()
    const asked = mount(LiveButton, { props: { act: async () => null }, slots: { default: 'A' } })
    await asked.trigger('click')
    await flushPromises()
    expect(asked.attributes('data-flash')).toBeUndefined()
    const sent = mount(LiveButton, { props: { act: async () => true }, slots: { default: 'B' } })
    await sent.trigger('click')
    await flushPromises()
    expect(sent.attributes('data-flash')).toBe('ok')
    vi.advanceTimersByTime(1500)
    await flushPromises()
    expect(sent.attributes('data-flash')).toBeUndefined()
  })

  it('does nothing while inactive', async () => {
    const act = vi.fn(async () => true)
    const wrapper = mount(LiveButton, { props: { act, disabled: true }, slots: { default: 'A' } })
    await wrapper.trigger('click')
    expect(act).not.toHaveBeenCalled()
  })
})
