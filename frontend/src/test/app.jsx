import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { BrowserRouter } from 'react-router'
import { vi } from 'vitest'
import App from '../App.jsx'
import { AuthProvider } from '../auth.jsx'
// The app loads these when first opened. Compiling them here keeps that time out of the
// first test to open one. TopRated is left out: chunk.test.jsx makes it fail to load.
import '../pages/Account.jsx'
import '../pages/Game.jsx'
import '../pages/Library.jsx'
import '../pages/Settings.jsx'
import '../pages/Upcoming.jsx'

export const alice = { user_id: 1, username: 'alice', is_demo: false }
export const demoUser = { user_id: 2, username: 'demo', is_demo: true }

export const game = {
  game_id: 7, title: 'Outer Wilds', year: 2019, steam_app_id: null,
  platforms: [{ platform_id: 1, name: 'PC', release_date: '2019-05-28' }],
  genres: [{ genre_id: 3, name: 'Adventure' }], developers: ['Mobius'], publishers: ['Annapurna'],
  average_rating: 9.5, rating_count: 2, review_count: 2,
}

export const page = (results, has_next = false) => ({ results, has_next })

// A reply with a status other than 200.
export const reply = (status, body) => ({ reply: true, status, body })

// Replaces fetch. Routes are keyed "METHOD /path", with or without the query string.
// A route is a body, a reply(), or a function of the request returning either.
export function mockApi(user, routes = {}) {
  const calls = []
  const all = {
    'GET /auth/me': { user },
    'GET /config': { registration_enabled: true, demo_enabled: true },
    'GET /platforms': [{ platform_id: 1, name: 'PC' }, { platform_id: 2, name: 'Switch' }],
    'GET /genres': [{ genre_id: 3, name: 'Adventure' }],
    'GET /search': page([]),
    ...routes,
  }
  vi.stubGlobal('fetch', async (url, { method = 'GET', body } = {}) => {
    const path = url.replace(/^\/api/, '')
    const call = { method, path, body: body && JSON.parse(body) }
    calls.push(call)
    let route = all[`${method} ${path}`] ?? all[`${method} ${path.split('?')[0]}`]
    if (typeof route === 'function') route = await route(call)
    if (route === undefined) route = reply(404, { detail: `No mock for ${method} ${path}` })
    const { status, body: data } = route?.reply ? route : reply(route === null ? 204 : 200, route)
    return new Response(status === 204 ? null : JSON.stringify(data), { status })
  })
  return calls
}

export function renderApp(path) {
  window.history.pushState({}, '', path)
  render(
    <BrowserRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>,
  )
  return userEvent.setup()
}

export const location = () => window.location.pathname + window.location.search

// Resolves once an alert contains the text. The design system keeps an empty alert region
// in the page, so there is always more than one.
export const findAlert = (text) => waitFor(() => {
  const alert = screen.getAllByRole('alert').find((el) => el.textContent.includes(text))
  if (!alert) throw new Error(`No alert containing "${text}"`)
  return alert
})
