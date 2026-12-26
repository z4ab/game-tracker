import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { alice, demoUser, findAlert, game, mockApi, page, renderApp, reply } from './app.jsx'

const slow = 'Too many requests. Try again in 3 seconds.'
const platforms = [{ platform_id: 6, name: 'PC (Microsoft Windows)' }, { platform_id: 130, name: 'Nintendo Switch' }]

describe('the platform filter', () => {
  // The list is a popover, which the test DOM counts as hidden even when open.
  const option = (name) => screen.queryByRole('option', { name, hidden: true })

  it('calls the Windows platform PC, and still finds it by "windows"', async () => {
    const calls = mockApi(null, { 'GET /platforms': platforms })
    const user = renderApp('/')
    const trigger = await screen.findByRole('button', { name: /^Platform/ })
    await waitFor(() => expect(option('PC')).toBeTruthy())
    expect(screen.queryByText('PC (Microsoft Windows)')).toBeNull()

    await user.click(trigger)
    await user.keyboard('windows')
    await waitFor(() => expect(option('Nintendo Switch')).toBeNull())
    await user.click(option('PC'))
    expect(trigger.textContent).toBe('PC')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/search?q=&page=1&platform=6')).toBe(true))
  })
})

describe('refusals from the server are shown', () => {
  it.each([
    ['/', 'GET /search'],
    ['/upcoming', 'GET /upcoming'],
    ['/top?genre=3', 'GET /genres/3/top'],
  ])('when %s is asked for too often', async (path, route) => {
    mockApi(null, { [route]: reply(429, { detail: slow }) })
    renderApp(path)
    await findAlert(slow)
  })

  it('while typing in the game picker, and no longer once it answers again', async () => {
    let refused = true
    mockApi(alice, {
      'GET /me/library': [],
      'GET /games': () => (refused ? reply(429, { detail: slow }) : [{ game_id: 7, title: 'Outer Wilds', year: 2019 }]),
    })
    const user = renderApp('/library')
    const box = await screen.findByRole('combobox', { name: 'Add a game' })
    await user.type(box, 'out')
    expect((await screen.findAllByText(slow)).length).toBeGreaterThan(0)
    expect(screen.queryByText(/no results/i)).toBeNull()

    refused = false
    await user.type(box, 'er')
    expect(await screen.findByText('Outer Wilds (2019)')).toBeTruthy()
    // Outside main, the announcer for screen readers keeps what it last said.
    expect(within(screen.getByRole('main')).queryByText(slow)).toBeNull()
  })

  it.each([
    [alice, 'Your library is full (5,000 games). Remove one to add another.'],
    [demoUser, 'The shared demo library is full (200 games). Remove one to add another, or create your own account.'],
  ])('when the library of $username is full', async (user_, detail) => {
    mockApi(user_, {
      'GET /games/7': game,
      'GET /games/7/reviews': page([]),
      'GET /me/games/7': { entry: null, review: null },
      'POST /me/library': reply(409, { detail }),
    })
    const user = renderApp('/games/7')
    await user.click(await screen.findByRole('button', { name: 'Add to library' }))
    await findAlert(detail)
  })

  it('when the review limit is reached', async () => {
    const detail = 'You have reached the limit of 5,000 reviews. Delete one to write another.'
    mockApi(alice, {
      'GET /games/7': game,
      'GET /games/7/reviews': page([]),
      'GET /me/games/7': { entry: null, review: null },
      'PUT /me/reviews/7': reply(409, { detail }),
    })
    const user = renderApp('/games/7')
    await user.type(await screen.findByRole('textbox', { name: /^Review/ }), 'Good')
    await user.click(screen.getByRole('button', { name: 'Post review' }))
    await findAlert(detail)
  })

  it.each([true, false])('when logging in too often (registration open: %s)', async (open) => {
    const detail = 'Too many attempts. Try again in 15 minutes.'
    mockApi(null, {
      'GET /config': { registration_enabled: open, demo_enabled: true },
      'POST /auth/demo': reply(429, { detail }),
    })
    const user = renderApp('/register')
    const demo = await screen.findByRole('button', { name: 'Try the demo account' })
    await user.click(demo)
    await findAlert(detail)
    expect(within(screen.getByRole('main')).getAllByText(detail)).toHaveLength(1)
  })
})
