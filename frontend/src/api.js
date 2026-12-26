// The one place that talks to the backend. Errors follow docs/architecture.md:
// {detail} with, for validation failures, {fields: {name: message}}.

export class ApiError extends Error {
  constructor(message, status, fields = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.fields = fields
  }
}

let onUnauthorized = () => {}
export const setUnauthorizedHandler = (handler) => { onUnauthorized = handler }

// Endpoints that need a session. A 401 from /auth/login is a wrong password, not an expiry.
const needsUser = (path) => /^\/me(\/|\?|$)/.test(path) || path === '/auth/password'

function fallbackMessage(status) {
  if (status === 429) return 'Too many requests. Wait a moment and try again.'
  if (status >= 502 && status <= 504) return 'The server is unavailable right now. Try again in a moment.'
  return `Something went wrong (error ${status}). Try again.`
}

export async function api(path, { method = 'GET', body, signal } = {}) {
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      signal,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0)
  }

  if (response.status === 204) return null
  // A proxy error page is not JSON; treat it as having no detail.
  const data = await response.json().catch(() => undefined)
  if (!response.ok) {
    if (response.status === 401 && needsUser(path)) onUnauthorized()
    const detail = typeof data?.detail === 'string' ? data.detail : fallbackMessage(response.status)
    throw new ApiError(detail, response.status, data?.fields)
  }
  if (data === undefined) throw new ApiError('The server sent a response that could not be read.', response.status)
  return data
}
