import { describe, expect, it, vi } from 'vitest'
import { api, ApiError, setUnauthorizedHandler } from '../api.js'
import { safeNext } from '../format.js'

const respond = (status, body) => vi.stubGlobal('fetch', async () => new Response(body, { status }))

describe('api', () => {
  it('keeps the message and fields of a validation error', async () => {
    respond(422, JSON.stringify({ detail: 'Check the form', fields: { username: 'Taken' } }))
    const error = await api('/auth/register', { method: 'POST', body: {} }).catch((e) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ message: 'Check the form', status: 422, fields: { username: 'Taken' } })
  })

  it('turns a network failure into a readable message', async () => {
    vi.stubGlobal('fetch', async () => { throw new TypeError('Failed to fetch') })
    await expect(api('/games/1')).rejects.toMatchObject({ status: 0, message: expect.stringContaining("Can't reach the server") })
  })

  it('leaves an abort alone', async () => {
    vi.stubGlobal('fetch', async () => { throw new DOMException('aborted', 'AbortError') })
    await expect(api('/games/1')).rejects.toMatchObject({ name: 'AbortError' })
  })

  it('has a message for errors that are not JSON', async () => {
    respond(502, '<html>Bad gateway</html>')
    await expect(api('/games/1')).rejects.toMatchObject({ status: 502, message: expect.stringContaining('unavailable') })
  })

  it('returns null for 204', async () => {
    respond(204, null)
    await expect(api('/auth/logout', { method: 'POST' })).resolves.toBeNull()
  })

  it('reports a 401 from user endpoints only', async () => {
    const expired = vi.fn()
    setUnauthorizedHandler(expired)
    respond(401, JSON.stringify({ detail: 'Wrong username or password' }))
    await api('/auth/login', { method: 'POST', body: {} }).catch(() => {})
    expect(expired).not.toHaveBeenCalled()
    await api('/me/library').catch(() => {})
    await api('/me', { method: 'DELETE', body: {} }).catch(() => {})
    expect(expired).toHaveBeenCalledTimes(2)
  })
})

describe('safeNext', () => {
  it.each(['https://evil.example', '//evil.example', '/\\evil.example', '/.//evil.example', 'library', '/login?next=/x', null])(
    'refuses %s', (next) => { expect(safeNext(next)).toBe('/') },
  )

  it('keeps a path on this site with its query', () => {
    expect(safeNext('/games/7?page=2')).toBe('/games/7?page=2')
  })
})
