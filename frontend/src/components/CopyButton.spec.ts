import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import CopyButton from './CopyButton.vue'
import { createPanelI18n } from '../i18n'
import { BUILT_IN } from '../texts'

// "Copy" answers both ways (DM-221 fix 2).
const en = BUILT_IN.en!

function clipboard(write: () => Promise<void>): void {
  Object.defineProperty(navigator, 'clipboard', { value: { writeText: write }, configurable: true })
}

function mounted(props: Record<string, unknown>) {
  const holder = document.createElement('div')
  holder.innerHTML = '<code id="the-text">ssh-ed25519 AAAA key</code><div id="mount"></div>'
  document.body.appendChild(holder)
  return mount(CopyButton, {
    props: { text: 'ssh-ed25519 AAAA key', testId: 'c', ...props },
    attachTo: holder.querySelector('#mount') as HTMLElement,
    global: { plugins: [createPanelI18n('en')] },
  })
}

afterEach(() => {
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('copy', () => {
  it('says "Copied" for a moment when the clipboard took the text', async () => {
    vi.useFakeTimers()
    const write = vi.fn(async () => {})
    clipboard(write)
    const wrapper = mounted({ target: 'the-text' })
    await wrapper.get('[data-test="c"]').trigger('click')
    await flushPromises()
    expect(write).toHaveBeenCalledWith('ssh-ed25519 AAAA key')
    expect(wrapper.get('[data-test="c"]').text()).toBe(en.copy.done)
    // changed by DM-229: a tick and a green flash, not the words alone
    expect(wrapper.get('[data-test="c"]').classes()).toContain('flash-ok')
    expect(wrapper.find('[data-test="c"] .tick').exists()).toBe(true)
    expect(wrapper.find('[data-test="copy-failed"]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(2_000)
    expect(wrapper.get('[data-test="c"]').text()).toBe(en.copy.copy)
  })

  it('when the clipboard refuses: says so and selects the text itself', async () => {
    clipboard(async () => {
      throw new DOMException('denied', 'NotAllowedError')
    })
    const wrapper = mounted({ target: 'the-text' })
    await wrapper.get('[data-test="c"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="copy-failed"]').text()).toBe(en.copy.failed)
    expect(wrapper.get('[data-test="c"]').text()).not.toBe(en.copy.done)
    expect(wrapper.get('[data-test="c"]').classes()).toContain('flash-err') // DM-229
    expect(window.getSelection()?.toString()).toBe('ssh-ed25519 AAAA key')
  })

  it('no clipboard at all, nothing on the page holds the text: shows it, selected', async () => {
    Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })
    const wrapper = mounted({})
    await wrapper.get('[data-test="c"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="copy-text"]').text()).toBe('ssh-ed25519 AAAA key')
    expect(window.getSelection()?.toString()).toBe('ssh-ed25519 AAAA key')
  })
})
