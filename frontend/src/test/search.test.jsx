import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { findAlert, game, location, mockApi, page, renderApp, reply } from './app.jsx'

const release = (game_id, title) => ({ game_id, title, platform_id: 1, platform: 'PC', release_date: '2020-01-02' })
const searches = (calls) => calls.filter((c) => c.path.startsWith('/search')).map((c) => c.path)

describe('search state', () => {
  it('is read from the address, so a shared link works', async () => {
    const calls = mockApi(null, { 'GET /search': page([release(1, 'Hades')]) })
    renderApp('/?q=had&platform=1&genre=3&page=2')
    expect(await screen.findByRole('link', { name: 'Hades' })).toBeTruthy()
    expect(searches(calls)).toContain('/search?q=had&page=2&platform=1&genre=3')
    expect(screen.getByRole('textbox', { name: 'Title' }).value).toBe('had')
  })

  it('goes into the address on search and paging, and back restores it', async () => {
    mockApi(null, { 'GET /search': ({ path }) => page([release(1, path.includes('q=zelda') ? 'Zelda' : 'Hades')], true) })
    const user = renderApp('/')
    await screen.findByRole('link', { name: 'Hades' })
    const box = screen.getByRole('textbox', { name: 'Title' })
    await user.type(box, 'zelda{Enter}')
    await screen.findByRole('link', { name: 'Zelda' })
    expect(location()).toBe('/?q=zelda')
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(location()).toBe('/?q=zelda&page=2'))

    window.history.go(-2)
    await screen.findByRole('link', { name: 'Hades' })
    expect(location()).toBe('/')
    await waitFor(() => expect(box.value).toBe(''))
  })

  it('says how the list is ordered, with and without a title', async () => {
    mockApi(null)
    const user = renderApp('/')
    expect(await screen.findByText(/^Most owned on Steam first/)).toBeTruthy()
    await user.type(screen.getByRole('textbox', { name: 'Title' }), 'zelda')
    expect(screen.getByText(/^Most owned on Steam first/)).toBeTruthy()
    await user.keyboard('{Enter}')
    expect(await screen.findByText(/^Best title matches first/)).toBeTruthy()
  })

  it('ignores a slow answer to an older search', async () => {
    let finish
    mockApi(null, {
      'GET /search': ({ path }) => (path.includes('q=new')
        ? page([release(2, 'New result')])
        : new Promise((resolve) => { finish = resolve })),
    })
    const user = renderApp('/')
    await user.type(await screen.findByRole('textbox', { name: 'Title' }), 'new{Enter}')
    await screen.findByRole('link', { name: 'New result' })
    finish(page([release(1, 'Old result')]))
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(screen.queryByRole('link', { name: 'Old result' })).toBeNull()
  })

  it('offers a retry when loading fails', async () => {
    let attempts = 0
    mockApi(null, {
      'GET /search': () => (++attempts === 1 ? reply(500, { detail: 'Something broke' }) : page([release(1, 'Hades')])),
    })
    const user = renderApp('/')
    await findAlert('Something broke')
    await user.click(within(screen.getByRole('main')).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('link', { name: 'Hades' })).toBeTruthy()
  })

  it('moves to the game page and focuses its heading', async () => {
    mockApi(null, {
      'GET /search': page([release(7, 'Outer Wilds')]),
      'GET /games/7': game,
      'GET /games/7/reviews': page([]),
    })
    const user = renderApp('/')
    await user.click(await screen.findByRole('link', { name: 'Outer Wilds' }))
    expect(location()).toBe('/games/7')
    await waitFor(() => expect(document.activeElement.tagName).toBe('H1'))
  })

  it('has a page for addresses that do not exist', async () => {
    mockApi(null)
    renderApp('/nope')
    expect(await screen.findByRole('heading', { level: 1, name: 'Page not found' })).toBeTruthy()
    expect(document.title).toBe('Page not found · Game Tracker')
  })
})
