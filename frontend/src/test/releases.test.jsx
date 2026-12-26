import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { formatDate } from '../format.js'
import { mockApi, page, renderApp } from './app.jsx'
import { onAPhone } from './narrow.js'

const release = { game_id: 7, title: 'Outer Wilds', platform_id: 6, platform: 'PC (Microsoft Windows)', release_date: '2019-05-28' }
const undated = { ...release, game_id: 8, title: 'Someday', release_date: null }
const routes = { 'GET /upcoming': page([release, undated]) }

const headers = () => screen.getAllByRole('columnheader').map((h) => h.textContent)
const rowOf = (title) => screen.getByRole('link', { name: title }).closest('tr')

describe('release tables', () => {
  it('has a column for each value on a wide screen, calling the Windows platform PC', async () => {
    mockApi(null, routes)
    renderApp('/upcoming')
    await screen.findByRole('link', { name: 'Outer Wilds' })
    expect(headers()).toEqual(['Title', 'Platform', 'Release date'])
    expect(within(rowOf('Outer Wilds')).getByRole('cell', { name: 'PC' })).toBeTruthy()
    expect(screen.queryByText(/Microsoft/)).toBeNull()
  })

  it('stacks platform and date under the title on a phone', async () => {
    onAPhone()
    mockApi(null, routes)
    renderApp('/upcoming')
    await screen.findByRole('link', { name: 'Outer Wilds' })
    expect(headers()).toEqual(['Release'])
    expect(within(rowOf('Outer Wilds')).getAllByRole('cell')).toHaveLength(1)
    expect(rowOf('Outer Wilds').textContent).toContain(`PC · ${formatDate('2019-05-28')}`)
    expect(rowOf('Someday').textContent).toContain('PC · TBA')
  })
})
