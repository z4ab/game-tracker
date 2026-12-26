import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { alice, findAlert, mockApi, renderApp, reply } from './app.jsx'
import { onAPhone } from './narrow.js'

const entry = { game_id: 7, title: 'Outer Wilds', status: 'playing', hours_played: 5, added_at: '2025-01-02T10:00:00Z' }
const writes = (calls) => calls.filter((c) => c.method !== 'GET')
const hoursBox = () => screen.findByRole('spinbutton', { name: 'Hours played in Outer Wilds' })

describe('library', () => {
  it('saves hours on Enter, not on each keystroke, sending the values it loaded', async () => {
    const calls = mockApi(alice, { 'GET /me/library': [entry], 'PUT /me/library/7': null })
    const user = renderApp('/library')
    const hours = await hoursBox()
    await user.clear(hours)
    await user.type(hours, '12.5')
    expect(writes(calls)).toHaveLength(0)
    await user.keyboard('{Enter}')
    await waitFor(() => expect(writes(calls)).toHaveLength(1))
    expect(writes(calls)[0].body).toEqual({ status: 'playing', hours_played: 12.5, expected_status: 'playing', expected_hours_played: 5 })
    await user.tab()
    expect(writes(calls)).toHaveLength(1)
  })

  it('saves hours on leaving the field', async () => {
    const calls = mockApi(alice, { 'GET /me/library': [entry], 'PUT /me/library/7': null })
    const user = renderApp('/library')
    const hours = await hoursBox()
    await user.clear(hours)
    await user.type(hours, '8')
    await user.tab()
    await waitFor(() => expect(writes(calls)).toHaveLength(1))
    expect(writes(calls)[0].body.hours_played).toBe(8)
  })

  it('shows the message and reloads after a conflict', async () => {
    let stored = entry
    const calls = mockApi(alice, {
      'GET /me/library': () => [stored],
      'PUT /me/library/7': () => {
        stored = { ...entry, hours_played: 30 }
        return reply(409, { detail: 'This entry changed on another device.' })
      },
    })
    const user = renderApp('/library')
    const hours = await hoursBox()
    await user.clear(hours)
    await user.type(hours, '6{Enter}')
    await findAlert('changed on another device')
    await waitFor(() => expect(calls.filter((c) => c.method === 'GET' && c.path === '/me/library')).toHaveLength(2))
    await waitFor(async () => expect((await hoursBox()).value).toBe('30'))
    // Leaving the field must not put the refused value back.
    await user.tab()
    expect(writes(calls)).toHaveLength(1)
    expect(calls.filter((c) => c.method === 'GET' && c.path === '/me/library')).toHaveLength(2)
  })

  it('removes an entry only after confirmation', async () => {
    const calls = mockApi(alice, { 'GET /me/library': [entry], 'DELETE /me/library/7': null })
    const user = renderApp('/library')
    await user.click(await screen.findByRole('button', { name: 'Remove Outer Wilds' }))
    expect(writes(calls)).toHaveLength(0)
    const dialog = screen.getByRole('alertdialog')
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(screen.queryByRole('link', { name: 'Outer Wilds' })).toBeNull())
    expect(writes(calls)).toMatchObject([{ method: 'DELETE', path: '/me/library/7' }])
  })
})

describe('library on a phone', () => {
  it('puts the controls under the title, and they still save', async () => {
    onAPhone()
    const calls = mockApi(alice, { 'GET /me/library': [entry], 'PUT /me/library/7': null })
    const user = renderApp('/library')
    const hours = await hoursBox()
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Game'])
    expect(screen.getByRole('button', { name: 'Remove Outer Wilds' })).toBeTruthy()
    await user.clear(hours)
    await user.type(hours, '9{Enter}')
    await waitFor(() => expect(writes(calls)).toHaveLength(1))
    expect(writes(calls)[0].body.hours_played).toBe(9)
  })
})
