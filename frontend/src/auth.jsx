import { createContext, startTransition, useContext, useEffect, useMemo, useState } from 'react'
import { api, setUnauthorizedHandler } from './api.js'
import { useLoad } from './hooks.js'

const AuthContext = createContext(null)
export const useAuth = () => useContext(AuthContext)

export function AuthProvider({ children }) {
  const me = useLoad('me', (signal) => api('/auth/me', { signal }))
  const config = useLoad('config', (signal) => api('/config', { signal }))
  // undefined until something sets it; then it overrides what /auth/me answered first.
  const [changed, setChanged] = useState(undefined)
  const user = changed === undefined ? me.data?.user : changed

  // Ask again rather than assume: the server is the authority on whether a session remains.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      api('/auth/me').then((data) => setChanged(data.user), () => setChanged(null))
    })
    return () => setUnauthorizedHandler(() => {})
  }, [])

  const actions = useMemo(() => {
    const enter = async (path, body) => {
      const data = await api(path, { method: 'POST', body })
      setChanged(data.user)
    }
    return {
      login: (username, password) => enter('/auth/login', { username, password }),
      register: (username, password) => enter('/auth/register', { username, password }),
      demo: () => enter('/auth/demo'),
      // A transition, so it lands together with the router's navigation away from a
      // page that needs an account.
      signedOut: () => startTransition(() => setChanged(null)),
    }
  }, [])

  const value = {
    ...actions,
    // undefined: not known yet. null: signed out.
    user,
    error: user === undefined ? me.error : undefined,
    retry: () => { me.reload(); config.reload() },
    config: config.data,
    configError: config.error,
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
