import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// Browser features the design system uses that jsdom does not have.
window.matchMedia ??= (query) => ({
  matches: false, media: query, onchange: null,
  addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {},
  dispatchEvent: () => false,
})
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} }
globalThis.IntersectionObserver ??= class { observe() {} unobserve() {} disconnect() {} takeRecords() { return [] } }
window.scrollTo = () => {}
Element.prototype.scrollIntoView ??= () => {}
Element.prototype.scrollTo ??= () => {}
HTMLDialogElement.prototype.showModal ??= function () { this.open = true }
HTMLDialogElement.prototype.show ??= function () { this.open = true }
HTMLDialogElement.prototype.close ??= function () { this.open = false }
HTMLElement.prototype.showPopover ??= () => {}
HTMLElement.prototype.hidePopover ??= () => {}
HTMLElement.prototype.togglePopover ??= () => {}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
