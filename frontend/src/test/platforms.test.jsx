import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { alice, mockApi, renderApp } from './app.jsx'

// In name order, as the server sends them.
const platforms = [
  { platform_id: 50, name: '3DO' },
  { platform_id: 4, name: 'Nintendo 64' },
  { platform_id: 6, name: 'PC (Microsoft Windows)' },
  { platform_id: 167, name: 'PlayStation 5' },
]
const routes = {
  'GET /platforms': platforms,
  'GET /me/platforms': { platform_ids: [4] },
  'PUT /me/platforms': ({ body }) => body,
}

const labels = (group) => within(screen.getByRole('group', { name: group })).getAllByRole('checkbox')
  .map((box) => box.labels[0].textContent)

describe('platform settings', () => {
  it('lists chosen, then popular, then the rest, and moves nothing until saved', async () => {
    mockApi(alice, routes)
    const user = renderApp('/settings')
    await screen.findByRole('checkbox', { name: 'PC' })
    expect(labels('Your platforms')).toEqual(['Nintendo 64'])
    expect(labels('Popular')).toEqual(['PC', 'PlayStation 5'])
    expect(labels('All other platforms')).toEqual(['3DO'])

    await user.click(screen.getByRole('checkbox', { name: '3DO' }))
    await user.click(screen.getByRole('checkbox', { name: 'Nintendo 64' }))
    expect(labels('Your platforms')).toEqual(['Nintendo 64'])
    expect(labels('All other platforms')).toEqual(['3DO'])

    await user.click(screen.getByRole('button', { name: 'Save platforms' }))
    await waitFor(() => expect(labels('Your platforms')).toEqual(['3DO']))
    expect(labels('All other platforms')).toEqual(['Nintendo 64'])
  })

  it('searches every group, including by the full Windows name', async () => {
    mockApi(alice, routes)
    const user = renderApp('/settings')
    await user.type(await screen.findByRole('textbox', { name: 'Search platforms' }), 'windows')
    expect(labels('Popular')).toEqual(['PC'])
    expect(screen.queryByRole('group', { name: 'Your platforms' })).toBeNull()
    expect(screen.queryByRole('group', { name: 'All other platforms' })).toBeNull()
  })
})
