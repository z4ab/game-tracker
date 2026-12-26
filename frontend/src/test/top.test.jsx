import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { mockApi, renderApp } from './app.jsx'
import { onAPhone } from './narrow.js'

describe('top rated on a phone', () => {
  it('puts the average and the number of ratings under the title', async () => {
    onAPhone()
    mockApi(null, { 'GET /genres/3/top': [{ game_id: 7, title: 'Outer Wilds', average_rating: 9.5, rating_count: 4 }] })
    renderApp('/top?genre=3')
    const link = await screen.findByRole('link', { name: 'Outer Wilds' })
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['#', 'Game'])
    expect(link.closest('tr').textContent).toContain('9.50 average · 4 ratings')
  })
})
