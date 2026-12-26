import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { alice, demoUser, findAlert, game, mockApi, page, renderApp, reply } from './app.jsx'

const review = (user_id, username, is_sample) => ({
  user_id, username, is_sample, score: 9, body: `Review by ${username}`, created_at: '2025-03-04T12:00:00Z',
})

const routes = (more) => ({
  'GET /games/7': game,
  'GET /games/7/reviews': page([]),
  'GET /me/games/7': { entry: null, review: null },
  ...more,
})

const writes = (calls) => calls.filter((c) => c.method !== 'GET')

describe('game page', () => {
  it('badges sample reviews only', async () => {
    mockApi(null, routes({ 'GET /games/7/reviews': page([review(5, 'sampled', true), review(6, 'real', false)]) }))
    renderApp('/games/7')
    await screen.findByText('Review by sampled')
    const badges = screen.getAllByText('Sample')
    expect(badges).toHaveLength(1)
    const sampled = screen.getByText('Review by sampled')
    expect(sampled.closest('.astryx-hstack, [class*=astryx-stack]')?.textContent ?? badges[0].parentElement.parentElement.textContent).toContain('sampled')
  })

  it('refuses a review with neither score nor text', async () => {
    const calls = mockApi(alice, routes())
    const user = renderApp('/games/7')
    await user.click(await screen.findByRole('button', { name: 'Post review' }))
    await findAlert('Give a score, write something, or both.')
    expect(writes(calls)).toHaveLength(0)
  })

  it('posts text without a score, and shows a field error from the server', async () => {
    const calls = mockApi(alice, routes({
      'PUT /me/reviews/7': reply(422, { detail: 'Check the form', fields: { body: 'That language is not allowed' } }),
    }))
    const user = renderApp('/games/7')
    await user.type(await screen.findByRole('textbox', { name: /^Review/ }), '  Loved it  ')
    await user.click(screen.getByRole('button', { name: 'Post review' }))
    expect(await screen.findByText('That language is not allowed')).toBeTruthy()
    expect(writes(calls)[0].body).toEqual({ score: null, body: 'Loved it' })
  })

  it('adds the game to the library', async () => {
    let entry = null
    const calls = mockApi(alice, routes({
      'GET /me/games/7': () => ({ entry, review: null }),
      'POST /me/library': ({ body }) => {
        entry = { status: body.status, hours_played: body.hours_played, added_at: '2025-03-04T12:00:00Z' }
        return reply(201, {})
      },
    }))
    const user = renderApp('/games/7')
    await user.click(await screen.findByRole('button', { name: 'Add to library' }))
    expect(await screen.findByRole('heading', { name: 'In your library' })).toBeTruthy()
    expect(writes(calls)[0].body).toEqual({ game_id: 7, status: 'backlog', hours_played: 0 })
  })

  it('tells the demo account why it cannot review', async () => {
    mockApi(demoUser, routes())
    renderApp('/games/7')
    expect(await screen.findByText("The demo account can't write reviews")).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Post review' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Add to library' })).toBeTruthy()
  })

  it('says when a game does not exist', async () => {
    mockApi(null, { 'GET /games/99': reply(404, { detail: 'Game not found' }), 'GET /games/99/reviews': reply(404, { detail: 'Game not found' }) })
    renderApp('/games/99')
    expect(await screen.findByRole('heading', { level: 1, name: 'Game not found' })).toBeTruthy()
  })
})

describe('settings', () => {
  const settings = { 'GET /me/platforms': { platform_ids: [1] } }

  it('hides password and deletion from the demo account', async () => {
    mockApi(demoUser, settings)
    renderApp('/settings')
    expect(await screen.findByRole('checkbox', { name: 'Switch' })).toBeTruthy()
    expect(screen.getByText('This is the shared demo account')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Change password' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Delete account' })).toBeNull()
  })

  it('saves the chosen platforms, including ones hidden by the search', async () => {
    const calls = mockApi(alice, { ...settings, 'PUT /me/platforms': ({ body }) => body })
    const user = renderApp('/settings')
    await user.type(await screen.findByRole('textbox', { name: 'Search platforms' }), 'swi')
    expect(screen.queryByRole('checkbox', { name: 'PC' })).toBeNull()
    await user.click(screen.getByRole('checkbox', { name: 'Switch' }))
    await user.click(screen.getByRole('button', { name: 'Save platforms' }))
    await waitFor(() => expect(writes(calls)[0]?.body).toEqual({ platform_ids: [1, 2] }))
    expect(await screen.findByText('Platforms saved.')).toBeTruthy()
  })

  it('deletes the account only after a password and a confirmation', async () => {
    const calls = mockApi(alice, { ...settings, 'DELETE /me': null })
    const user = renderApp('/settings')
    await user.click(await screen.findByRole('button', { name: 'Delete account' }))
    expect(screen.getAllByText('Enter your password.').length).toBeGreaterThan(0)
    await user.type(screen.getByLabelText(/password to confirm/i), 'correct horse')
    await user.click(screen.getByRole('button', { name: 'Delete account' }))
    expect(writes(calls)).toHaveLength(0)
    await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Delete for good' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Discover' })).toBeTruthy()
    expect(writes(calls)).toMatchObject([{ method: 'DELETE', path: '/me', body: { password: 'correct horse' } }])
  })
})
