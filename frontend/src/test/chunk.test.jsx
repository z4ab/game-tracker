import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { location, mockApi, renderApp } from './app.jsx'

// What a browser sees after a new deployment: the page's file is no longer there.
vi.mock('../pages/TopRated.jsx', () => { throw new Error('404') })

describe('a page that fails to load', () => {
  it('offers a reload, and the rest of the app still works', async () => {
    // React reports caught errors to the console.
    vi.spyOn(console, 'error').mockImplementation(() => {})
    mockApi(null)
    const user = renderApp('/')
    await user.click(await screen.findByRole('link', { name: 'Top rated' }))

    const heading = await screen.findByRole('heading', { level: 1, name: 'This page could not be loaded' })
    expect(screen.getByRole('button', { name: 'Reload' })).toBeTruthy()
    expect(document.title).toBe('This page could not be loaded · Game Tracker')
    await waitFor(() => expect(document.activeElement).toBe(heading))

    await user.click(screen.getByRole('link', { name: 'Discover' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Discover' })).toBeTruthy()
    expect(location()).toBe('/')
  })
})
