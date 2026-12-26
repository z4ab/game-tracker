import { vi } from 'vitest'

// Makes the app see a phone-width screen. afterEach in setup.js restores the real one.
export const onAPhone = () => vi.stubGlobal('matchMedia', (query) => ({
  matches: query === '(max-width: 600px)', media: query, onchange: null,
  addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {},
  dispatchEvent: () => false,
}))
