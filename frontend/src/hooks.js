import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'

// Loads data for `key`. A result that arrives after the key changed is dropped, and data for
// an old key is never shown. reload() keeps the current data on screen while it refetches.
// A null key loads nothing.
export function useLoad(key, load) {
  const [state, setState] = useState({ key: null })
  const [attempt, setAttempt] = useState(0)
  const loadRef = useRef(load)
  useLayoutEffect(() => { loadRef.current = load })

  useEffect(() => {
    if (key === null) return undefined
    const controller = new AbortController()
    const settle = (result) => { if (!controller.signal.aborted) setState({ key, ...result }) }
    loadRef.current(controller.signal).then((data) => settle({ data }), (error) => settle({ error }))
    return () => controller.abort()
  }, [key, attempt])

  const current = state.key === key ? state : {}
  return {
    data: current.data,
    error: current.error,
    reload: () => {
      setState((s) => ({ ...s, error: undefined }))
      setAttempt((n) => n + 1)
    },
    setData: (change) => setState((s) => (s.data === undefined ? s : { ...s, data: change(s.data) })),
  }
}

// Runs one action at a time, so a double click or repeated Enter cannot submit twice.
export function useAction() {
  const running = useRef(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)

  async function run(action) {
    if (running.current) return
    running.current = true
    setPending(true)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(e)
    } finally {
      running.current = false
      setPending(false)
    }
  }

  return { run, pending, error }
}

// Search parameters as page state, so back, reload and shared links keep working.
export function useQuery() {
  const [params, setParams] = useSearchParams()
  // Empty values are left out to keep links short.
  function update(changes) {
    const next = new URLSearchParams(params)
    for (const [name, value] of Object.entries(changes)) {
      if (value === null || value === undefined || value === '') next.delete(name)
      else next.set(name, value)
    }
    setParams(next)
  }
  const page = /^[1-9]\d*$/.test(params.get('page') ?? '') ? Number(params.get('page')) : 1
  return { params, page, update }
}
