import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { alice, findAlert, game, location, mockApi, page, renderApp, reply } from './app.jsx'

const main = () => within(screen.getByRole('main'))

describe('accounts', () => {
  it('sends a signed-out visitor to log in and back to where they were', async () => {
    mockApi(null, { 'POST /auth/login': { user: alice }, 'GET /me/library': [] })
    const user = renderApp('/library?tab=playing')
    await waitFor(() => expect(location()).toBe('/login?next=%2Flibrary%3Ftab%3Dplaying'))
    await user.type(await main().findByLabelText(/username/i), 'alice')
    await user.type(main().getByLabelText(/^password/i), 'correct horse')
    await user.click(main().getByRole('button', { name: 'Log in' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Your library' })).toBeTruthy()
    expect(location()).toBe('/library?tab=playing')
  })

  it('does not follow a next parameter to another site', async () => {
    mockApi(null, { 'POST /auth/demo': { user: alice } })
    const user = renderApp('/login?next=//evil.example/x')
    await user.click(await screen.findByRole('button', { name: 'Try the demo account' }))
    await waitFor(() => expect(location()).toBe('/'))
  })

  it('shows the server message for a wrong password', async () => {
    mockApi(null, { 'POST /auth/login': reply(401, { detail: 'Wrong username or password' }) })
    const user = renderApp('/login')
    await user.type(await screen.findByLabelText(/username/i), 'alice')
    await user.type(screen.getByLabelText(/^password/i), 'wrong password')
    await user.click(main().getByRole('button', { name: 'Log in' }))
    await findAlert('Wrong username or password')
    expect(location()).toBe('/login')
  })

  it('checks a new account before sending it', async () => {
    const calls = mockApi(null)
    const user = renderApp('/register')
    await user.type(await screen.findByLabelText(/username/i), 'a b')
    await user.type(screen.getByLabelText(/^password/i), 'short')
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(screen.getByText('Use 3 to 30 letters, digits or underscores.')).toBeTruthy()
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(0)
  })

  it('submits once however often the button is pressed', async () => {
    let finish
    const calls = mockApi(null, { 'POST /auth/demo': () => new Promise((resolve) => { finish = resolve }) })
    const user = renderApp('/login')
    const button = await screen.findByRole('button', { name: 'Try the demo account' })
    await user.click(button)
    await user.click(button)
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1)
    finish({ user: alice })
    await waitFor(() => expect(location()).toBe('/'))
  })

  it('logs out from a protected page to Discover, not the login page', async () => {
    mockApi(alice, { 'GET /me/library': [], 'POST /auth/logout': null })
    const user = renderApp('/library')
    await user.click(await screen.findByRole('button', { name: 'Log out' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Discover' })).toBeTruthy()
    expect(location()).toBe('/')
  })

  it('returns to the login page when the session has expired', async () => {
    let signedIn = true
    mockApi(alice, {
      'GET /auth/me': () => ({ user: signedIn ? alice : null }),
      'GET /me/library': () => {
        signedIn = false
        return reply(401, { detail: 'Please log in' })
      },
    })
    renderApp('/library')
    await waitFor(() => expect(location()).toBe('/login?next=%2Flibrary'))
  })

  it('invites a signed-out visitor to log in on a game page', async () => {
    mockApi(null, { 'GET /games/7': game, 'GET /games/7/reviews': page([]) })
    renderApp('/games/7')
    const link = await main().findByRole('link', { name: 'Log in' })
    expect(link.getAttribute('href')).toBe('/login?next=%2Fgames%2F7')
  })
})
