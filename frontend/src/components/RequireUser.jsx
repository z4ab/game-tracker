import { Navigate, useLocation } from 'react-router'
import { useAuth } from '../auth.jsx'
import { loginPath } from '../format.js'
import { Page } from './Page.jsx'
import { ErrorBanner, Loading } from './status.jsx'

// For pages that only make sense with an account.
export function RequireUser({ title, children }) {
  const { user, error, retry } = useAuth()
  const location = useLocation()
  if (user === null) return <Navigate to={loginPath(location)} replace />
  if (!user) {
    return <Page title={title}>{error ? <ErrorBanner error={error} onRetry={retry} /> : <Loading />}</Page>
  }
  // The key drops everything loaded for a previous account.
  return <div key={user.user_id} style={{ display: 'contents' }}>{children(user)}</div>
}
